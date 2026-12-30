FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml ./
COPY boma ./boma
RUN pip install --no-cache-dir . && useradd --create-home boma && mkdir /data && chown boma /data
USER boma
ENV BOMA_DATA=/data
VOLUME /data
EXPOSE 8800
CMD ["python", "-m", "boma"]
