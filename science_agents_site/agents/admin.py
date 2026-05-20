from django.contrib import admin
from .models import Article, ResearchDocument, TextChunk


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = ('short_title', 'source', 'year', 'doi')
    search_fields = ('title', 'doi', 'abstract', 'authors')
    list_filter = ('source', 'year')

    def short_title(self, obj):
        return obj.title[:80]


@admin.register(ResearchDocument)
class ResearchDocumentAdmin(admin.ModelAdmin):
    list_display = ('title', 'created_at', 'source_article')
    search_fields = ('title', 'text')


@admin.register(TextChunk)
class TextChunkAdmin(admin.ModelAdmin):
    list_display = ('document', 'order')
    search_fields = ('text',)
