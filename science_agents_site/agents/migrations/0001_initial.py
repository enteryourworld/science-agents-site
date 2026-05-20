# Generated manually for the educational project.
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='Article',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.TextField()),
                ('authors', models.TextField(blank=True)),
                ('year', models.IntegerField(blank=True, null=True)),
                ('source', models.CharField(choices=[('crossref', 'Crossref'), ('arxiv', 'arXiv'), ('scopus', 'Scopus'), ('wos', 'Web of Science'), ('elibrary', 'eLibrary'), ('manual', 'Manual')], default='manual', max_length=32)),
                ('doi', models.CharField(blank=True, db_index=True, max_length=255)),
                ('url', models.URLField(blank=True, max_length=1000)),
                ('abstract', models.TextField(blank=True)),
                ('summary_ru', models.TextField(blank=True)),
                ('translation_ru', models.TextField(blank=True)),
                ('analysis_ru', models.TextField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={'ordering': ['-year', 'title']},
        ),
        migrations.CreateModel(
            name='ResearchDocument',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=255)),
                ('text', models.TextField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('source_article', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to='agents.article')),
            ],
            options={'ordering': ['-created_at']},
        ),
        migrations.CreateModel(
            name='TextChunk',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('order', models.PositiveIntegerField(default=0)),
                ('text', models.TextField()),
                ('document', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='chunks', to='agents.researchdocument')),
            ],
            options={'ordering': ['document_id', 'order']},
        ),
    ]
