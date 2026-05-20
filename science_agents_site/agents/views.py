from django.contrib import messages
from django.shortcuts import render
from django.utils import timezone

from .models import Article, ResearchDocument
from .services import AnalysisService, ArticleSearchService, DEFAULT_TOPIC, RAGService


def home(request):
    return render(request, 'agents/home.html')


def lab2_search(request):
    articles = Article.objects.all()[:20]
    notes = []
    query = DEFAULT_TOPIC
    analyzed = False

    if request.method == 'POST':
        query = request.POST.get('query', DEFAULT_TOPIC).strip() or DEFAULT_TOPIC
        max_per_source = int(request.POST.get('max_per_source', '6'))
        analyzed = request.POST.get('with_llm') == 'on'
        service = ArticleSearchService()
        articles, notes = service.search_all(query=query, max_per_source=max_per_source)

        if analyzed:
            analyzer = AnalysisService()
            # Чтобы защита не зависла, анализируем только первые 5 найденных статей.
            articles = [analyzer.analyze_article(article) for article in articles[:5]] + articles[5:]

        messages.success(request, f'Поиск завершен. Найдено/обновлено статей: {len(articles)}')

    return render(request, 'agents/lab2.html', {
        'articles': articles,
        'notes': notes,
        'query': query,
        'from_year': timezone.now().year - 5,
        'analyzed': analyzed,
    })


def lab3_rag(request):
    rag_answer = ''
    used_chunks = []
    question = ''

    if request.method == 'POST':
        form_type = request.POST.get('form_type')
        if form_type == 'upload_text':
            title = request.POST.get('title', '').strip() or 'Загруженный текст'
            text = request.POST.get('text', '').strip()
            if text:
                RAGService().index_document(title=title, text=text)
                messages.success(request, 'Документ добавлен в RAG-базу и разбит на фрагменты.')
            else:
                messages.error(request, 'Вставьте текст статьи, аннотации или конспекта.')
        elif form_type == 'ask':
            question = request.POST.get('question', '').strip()
            rag_answer, used_chunks = RAGService().answer(question)

    documents = ResearchDocument.objects.prefetch_related('chunks')[:15]
    return render(request, 'agents/lab3.html', {
        'documents': documents,
        'rag_answer': rag_answer,
        'used_chunks': used_chunks,
        'question': question,
    })
