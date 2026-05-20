import re
import time
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Iterable
from urllib.parse import quote_plus

import feedparser
import requests
from bs4 import BeautifulSoup
from django.conf import settings
from django.db import transaction
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .models import Article, ResearchDocument, TextChunk

DEFAULT_TOPIC = (
    'water dissociation recombination molecules transport processes '
    'electromembrane systems electrodialysis ion exchange membranes'
)


def strip_html(value: str) -> str:
    if not value:
        return ''
    return BeautifulSoup(value, 'html.parser').get_text(' ', strip=True)


def shorten(text: str, limit: int = 900) -> str:
    text = re.sub(r'\s+', ' ', text or '').strip()
    return text if len(text) <= limit else text[:limit].rsplit(' ', 1)[0] + '...'


@dataclass
class SearchNote:
    source: str
    text: str


class ArticleSearchService:
    """Collects metadata from open APIs and from paid connectors when keys are configured."""

    def __init__(self):
        self.from_year = date.today().year - 5
        self.to_year = date.today().year
        self.notes: list[SearchNote] = []

    def search_all(self, query: str, max_per_source: int = 8) -> tuple[list[Article], list[SearchNote]]:
        query = query.strip() or DEFAULT_TOPIC
        articles: list[Article] = []
        articles += self.search_crossref(query, max_per_source)
        articles += self.search_arxiv(query, max_per_source)
        articles += self.search_scopus(query, max_per_source)
        articles += self.search_wos(query, max_per_source)
        self.notes.append(SearchNote('eLibrary', 'Для eLibrary в учебном проекте оставлен ручной импорт: база не предоставляет простой открытый REST API. Можно экспортировать найденные статьи вручную и добавить их через админку.'))
        return self._deduplicate(articles), self.notes

    def search_crossref(self, query: str, rows: int) -> list[Article]:
        url = 'https://api.crossref.org/works'
        params = {
            'query': query,
            'rows': rows,
            'filter': f'from-pub-date:{self.from_year}-01-01,until-pub-date:{self.to_year}-12-31,type:journal-article',
            'select': 'DOI,title,author,published-print,published-online,published,URL,abstract,container-title',
            'mailto': settings.CONTACT_EMAIL,
        }
        try:
            response = requests.get(url, params=params, timeout=20)
            response.raise_for_status()
            items = response.json().get('message', {}).get('items', [])
        except Exception as exc:
            self.notes.append(SearchNote('Crossref', f'Ошибка запроса Crossref: {exc}'))
            return []

        result = []
        for item in items:
            title = (item.get('title') or ['Без названия'])[0]
            year = self._extract_year(item)
            if year and year < self.from_year:
                continue
            authors = []
            for author in item.get('author', [])[:6]:
                name = ' '.join(filter(None, [author.get('given'), author.get('family')]))
                if name:
                    authors.append(name)
            result.append(self._save_article({
                'title': title,
                'authors': ', '.join(authors),
                'year': year,
                'source': 'crossref',
                'doi': item.get('DOI', ''),
                'url': item.get('URL', ''),
                'abstract': strip_html(item.get('abstract', '')),
            }))
        return result

    def search_arxiv(self, query: str, rows: int) -> list[Article]:
        # arXiv syntax is stricter, therefore the natural-language query is sent as all:<query>.
        url = (
            'https://export.arxiv.org/api/query?'
            f'search_query=all:{quote_plus(query)}&start=0&max_results={rows}'
            '&sortBy=submittedDate&sortOrder=descending'
        )
        try:
            feed = feedparser.parse(url)
        except Exception as exc:
            self.notes.append(SearchNote('arXiv', f'Ошибка запроса arXiv: {exc}'))
            return []

        result = []
        for entry in feed.entries:
            year = int(entry.published[:4]) if getattr(entry, 'published', '') else None
            if year and year < self.from_year:
                continue
            doi = getattr(entry, 'arxiv_doi', '') or ''
            authors = ', '.join(a.name for a in getattr(entry, 'authors', [])[:6])
            result.append(self._save_article({
                'title': re.sub(r'\s+', ' ', entry.title).strip(),
                'authors': authors,
                'year': year,
                'source': 'arxiv',
                'doi': doi,
                'url': entry.link,
                'abstract': re.sub(r'\s+', ' ', entry.summary).strip(),
            }))
        return result

    def search_scopus(self, query: str, rows: int) -> list[Article]:
        if not settings.ELSEVIER_API_KEY:
            self.notes.append(SearchNote('Scopus', 'Scopus подключается через ELSEVIER_API_KEY. Без ключа сайт показывает демо-режим и использует открытые источники.'))
            return []
        url = 'https://api.elsevier.com/content/search/scopus'
        params = {
            'query': f'TITLE-ABS-KEY({query}) AND PUBYEAR > {self.from_year - 1}',
            'count': rows,
        }
        headers = {'X-ELS-APIKey': settings.ELSEVIER_API_KEY, 'Accept': 'application/json'}
        try:
            response = requests.get(url, params=params, headers=headers, timeout=25)
            response.raise_for_status()
            entries = response.json().get('search-results', {}).get('entry', [])
        except Exception as exc:
            self.notes.append(SearchNote('Scopus', f'Ошибка Scopus API: {exc}'))
            return []

        result = []
        for item in entries:
            cover_date = item.get('prism:coverDate', '')
            year = int(cover_date[:4]) if cover_date[:4].isdigit() else None
            result.append(self._save_article({
                'title': item.get('dc:title', 'Без названия'),
                'authors': item.get('dc:creator', ''),
                'year': year,
                'source': 'scopus',
                'doi': item.get('prism:doi', ''),
                'url': item.get('prism:url', ''),
                'abstract': item.get('dc:description', ''),
            }))
        return result

    def search_wos(self, query: str, rows: int) -> list[Article]:
        if not settings.WOS_API_KEY:
            self.notes.append(SearchNote('Web of Science', 'Web of Science API требует WOS_API_KEY и подписку организации. В коде оставлена точка подключения, но без ключа источник не опрашивается.'))
            return []
        # У WoS API разные тарифы и эндпоинты. Чтобы проект не падал на защите,
        # здесь безопасная заглушка: ключ проверяется, но запрос лучше дописать под API, который выдал вуз.
        self.notes.append(SearchNote('Web of Science', 'Ключ найден. Допишите endpoint под доступ вашей организации: WoS Expanded/Lite могут отличаться по формату запроса.'))
        return []

    def _save_article(self, data: dict) -> Article:
        doi = data.get('doi') or ''
        title = data.get('title') or 'Без названия'
        lookup = {'doi': doi} if doi else {'title': title, 'source': data.get('source', 'manual')}
        article, _ = Article.objects.update_or_create(
            defaults=data,
            **lookup,
        )
        if article.abstract:
            RAGService().index_document(
                title=f'Статья: {article.title[:180]}',
                text='\n'.join(filter(None, [article.title, article.abstract, article.summary_ru, article.analysis_ru])),
                article=article,
            )
        return article

    def _extract_year(self, item: dict) -> int | None:
        for key in ('published-print', 'published-online', 'published'):
            parts = item.get(key, {}).get('date-parts')
            if parts and parts[0]:
                return int(parts[0][0])
        return None

    def _deduplicate(self, articles: Iterable[Article]) -> list[Article]:
        seen = set()
        unique = []
        for article in articles:
            key = article.doi.lower() if article.doi else article.title.lower()[:100]
            if key in seen:
                continue
            seen.add(key)
            unique.append(article)
        return unique


class GigaChatClient:
    """Tiny REST client. If no key is configured, returns an extractive fallback."""

    # Кеш токена общий для всех экземпляров клиента в рамках запущенного Django-процесса.
    # GigaChat возвращает expires_at, а сам access token действует около 30 минут.
    _cached_token: str | None = None
    _expires_at: float = 0.0

    def __init__(self):
        self.auth_key = settings.GIGACHAT_AUTH_KEY
        self.verify_ssl = settings.GIGACHAT_VERIFY_SSL
        self.model = settings.GIGACHAT_MODEL
        self.scope = getattr(settings, 'GIGACHAT_SCOPE', 'GIGACHAT_API_PERS')

    def available(self) -> bool:
        return bool(self.auth_key)

    def complete(self, prompt: str) -> str:
        if not self.auth_key:
            return (
                "LLM-ключ не задан, поэтому включен демонстрационный режим. "
                "Ниже краткий extractive-ответ по переданному контексту:\n\n"
                + self._fallback(prompt)
            )

        try:
            token = self._get_token()
        except Exception as e:
            return (
                "GigaChat сейчас недоступен или возникла ошибка при получении access token. "
                "Включен демонстрационный extractive-режим.\n\n"
                f"Техническая причина: {type(e).__name__}: {e}\n\n"
                + self._fallback(prompt)
            )

        try:
            response = requests.post(
                "https://gigachat.devices.sberbank.ru/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json={
                    "model": self.model,
                    "messages": [
                        {
                            "role": "user",
                            "content": prompt,
                        }
                    ],
                    "temperature": 0.2,
                },
                timeout=60,
                verify=self.verify_ssl,
            )

            if not response.ok:
                return (
                    "GigaChat вернул ошибку при генерации ответа. "
                    "Включен демонстрационный extractive-режим.\n\n"
                    f"Статус ошибки: {response.status_code}\n"
                    f"Ответ API: {response.text}\n\n"
                    + self._fallback(prompt)
                )

            data = response.json()
            return data["choices"][0]["message"]["content"]

        except Exception as e:
            return (
                "GigaChat сейчас недоступен или возникла ошибка SSL/сети. "
                "Включен демонстрационный extractive-режим.\n\n"
                f"Техническая причина: {type(e).__name__}: {e}\n\n"
                + self._fallback(prompt)
            )

    def _get_token(self) -> str:
        # Берем токен из кеша, пока до истечения остается хотя бы 60 секунд.
        now = time.time()
        if type(self)._cached_token and now < type(self)._expires_at - 60:
            return type(self)._cached_token

        auth_key = (self.auth_key or '').strip().strip('"').strip("'")

        if auth_key.lower().startswith('basic '):
            auth_key = auth_key.split(' ', 1)[1].strip()

        headers = {
            'Authorization': f'Basic {auth_key}',
            'RqUID': str(uuid.uuid4()),
            'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json',
        }
        response = requests.post(
            'https://ngw.devices.sberbank.ru:9443/api/v2/oauth',
            headers=headers,
            data={'scope': self.scope},
            timeout=30,
            verify=self.verify_ssl,
        )
        if not response.ok:
            print("GigaChat OAuth status:", response.status_code)
            print("GigaChat OAuth body:", response.text)

        response.raise_for_status()
        data = response.json()

        token = data['access_token']
        expires_at = data.get('expires_at')

        # В разных примерах expires_at встречается в секундах и миллисекундах.
        # Обрабатываем оба варианта, а если поля нет — ставим безопасные 29 минут.
        if expires_at:
            expires_at = float(expires_at)
            if expires_at > 10_000_000_000:
                expires_at = expires_at / 1000
        else:
            expires_at = now + 29 * 60

        type(self)._cached_token = token
        type(self)._expires_at = expires_at
        return token

    def _fallback(self, prompt: str) -> str:
        text = re.sub(r'\s+', ' ', prompt).strip()
        return (
            'LLM-ключ не задан, поэтому включен демонстрационный режим. '\
            'Ниже краткий extractive-ответ по переданному контексту:\n\n'
            f'{shorten(text, 1200)}'
        )


class AnalysisService:
    def __init__(self):
        self.llm = GigaChatClient()

    def analyze_article(self, article: Article) -> Article:
        prompt = f"""
Проанализируй научную статью для обзора литературы по теме влияния диссоциации/рекомбинации молекул воды на процессы переноса в электромембранных системах.

Название: {article.title}
Авторы: {article.authors}
Год: {article.year}
DOI: {article.doi or 'нет'}
Аннотация: {article.abstract or 'аннотация не найдена'}

Сделай строго 3 блока:
1) Краткий саммариз на русском.
2) Перевод/пересказ аннотации на русском.
3) Анализ: теоретическая или экспериментальная работа, что изучали, какие процессы переноса затронуты, полезность для темы.
"""
        answer = self.llm.complete(prompt)
        article.analysis_ru = answer
        # For a simple demo the full LLM answer is shown as analysis; summary is short extract.
        article.summary_ru = shorten(answer, 600)
        article.translation_ru = ''
        article.save(update_fields=['analysis_ru', 'summary_ru', 'translation_ru'])
        if article.abstract:
            RAGService().index_document(
                title=f'Статья: {article.title[:180]}',
                text='\n'.join(filter(None, [article.title, article.abstract, article.analysis_ru])),
                article=article,
            )
        return article


class RAGService:
    def chunk_text(self, text: str, size: int = 900, overlap: int = 120) -> list[str]:
        text = re.sub(r'\s+', ' ', text or '').strip()
        if not text:
            return []
        chunks = []
        start = 0
        while start < len(text):
            chunk = text[start:start + size]
            chunks.append(chunk.strip())
            start += max(size - overlap, 1)
        return chunks

    @transaction.atomic
    def index_document(self, title: str, text: str, article: Article | None = None) -> ResearchDocument:
        document, _ = ResearchDocument.objects.update_or_create(
            title=title[:255],
            source_article=article,
            defaults={'text': text},
        )
        document.chunks.all().delete()
        for index, chunk in enumerate(self.chunk_text(text)):
            TextChunk.objects.create(document=document, order=index, text=chunk)
        return document

    def retrieve(self, question: str, top_k: int = 4) -> list[TextChunk]:
        chunks = list(TextChunk.objects.select_related('document').all())
        if not chunks:
            return []
        corpus = [chunk.text for chunk in chunks]
        vectorizer = TfidfVectorizer(stop_words=None, ngram_range=(1, 2))
        matrix = vectorizer.fit_transform(corpus + [question])
        similarities = cosine_similarity(matrix[-1], matrix[:-1]).flatten()
        ranked = sorted(zip(chunks, similarities), key=lambda item: item[1], reverse=True)
        return [chunk for chunk, score in ranked[:top_k] if score > 0]

    def answer(self, question: str) -> tuple[str, list[TextChunk]]:
        chunks = self.retrieve(question)
        if not chunks:
            return 'В базе RAG пока нет документов. Сначала выполните поиск в лабе 2 или загрузите текст статьи/конспекта.', []
        context = '\n\n'.join(
            f'Источник: {chunk.document.title}\nФрагмент: {chunk.text}'
            for chunk in chunks
        )
        prompt = f"""
Ты помощник ученого. Отвечай только на основе контекста. Если данных недостаточно, так и скажи.

Вопрос: {question}

Контекст RAG:
{context}

Сформируй ответ:
- короткий вывод;
- 3-5 пунктов с фактами из контекста;
- какие источники/фрагменты использованы;
- что еще нужно проверить в Scopus/WoS/eLibrary.
"""
        answer = GigaChatClient().complete(prompt)
        return answer, chunks
