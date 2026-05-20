from django.db import models


class Article(models.Model):
    SOURCE_CHOICES = [
        ('crossref', 'Crossref'),
        ('arxiv', 'arXiv'),
        ('scopus', 'Scopus'),
        ('wos', 'Web of Science'),
        ('elibrary', 'eLibrary'),
        ('manual', 'Manual'),
    ]

    title = models.TextField()
    authors = models.TextField(blank=True)
    year = models.IntegerField(null=True, blank=True)
    source = models.CharField(max_length=32, choices=SOURCE_CHOICES, default='manual')
    doi = models.CharField(max_length=255, blank=True, db_index=True)
    url = models.URLField(blank=True, max_length=1000)
    abstract = models.TextField(blank=True)
    summary_ru = models.TextField(blank=True)
    translation_ru = models.TextField(blank=True)
    analysis_ru = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-year', 'title']

    def __str__(self):
        return self.title[:120]


class ResearchDocument(models.Model):
    title = models.CharField(max_length=255)
    text = models.TextField()
    source_article = models.ForeignKey(Article, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class TextChunk(models.Model):
    document = models.ForeignKey(ResearchDocument, related_name='chunks', on_delete=models.CASCADE)
    order = models.PositiveIntegerField(default=0)
    text = models.TextField()

    class Meta:
        ordering = ['document_id', 'order']

    def __str__(self):
        return f'{self.document.title} / chunk {self.order}'
