# Reproduces the whole pipeline in a clean environment.
#   docker build -t breakpoint .
#   docker run --rm -v "$PWD/out:/app/demo_out" breakpoint                     # dry run with simulated models, no keys
#   docker run --rm -e GEMINI_API_KEY -v "$PWD/out:/app/report" breakpoint gemini:<model-id>
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV MPLCONFIGDIR=/tmp/mpl
ENTRYPOINT ["sh", "run_all.sh"]
