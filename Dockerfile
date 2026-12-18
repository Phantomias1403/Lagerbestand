FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/lagerbestand_site
COPY requirements.txt /app/
RUN python -m pip install --no-cache-dir -r /app/requirements.txt && useradd --create-home --uid 10001 lager
COPY --chown=lager:lager lagerbestand_site/ ./
COPY --chown=lager:lager docs/easybill.csv /app/docs/
RUN mkdir -p media backups staticfiles && chown lager:lager media backups staticfiles
USER lager
RUN python manage.py collectstatic --noinput
CMD ["gunicorn","lagerbestand_site.wsgi:application","--bind","0.0.0.0:8000","--workers","3","--timeout","300"]
