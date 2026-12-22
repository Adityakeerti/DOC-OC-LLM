# Stage 1: Build React Frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Build llama-server from source (portable CPU build)
FROM python:3.11-slim AS llama-builder
ENV DEBIAN_FRONTEND=noninteractive
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends \
    git build-essential cmake ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
ARG LLAMA_BUILD_JOBS=4
ARG LLAMA_CPP_REV=58b4833a34600790b5daa4ef51e6c165b496bd41
RUN git init /llama.cpp && \
    git -C /llama.cpp fetch --depth 1 https://github.com/ggml-org/llama.cpp.git "$LLAMA_CPP_REV" && \
    git -C /llama.cpp checkout --detach FETCH_HEAD && \
    cmake -B /llama.cpp/build -S /llama.cpp -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF \
        -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_SERVER=ON -DLLAMA_OPENSSL=OFF \
        -DLLAMA_USE_PREBUILT_UI=OFF && \
    cmake --build /llama.cpp/build --target llama-server -j"$LLAMA_BUILD_JOBS"

# Stage 3: Final Production Container (Hugging Face Spaces & Cloud Compatible)
FROM python:3.11-slim
WORKDIR /app

# Install system dependencies
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    libgomp1 \
    tesseract-ocr \
    tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

# Copy llama-server binary from Stage 2
COPY --from=llama-builder /llama.cpp/build/bin/llama-server /usr/local/bin/llama-server
RUN llama-server --version

# Set up user for Hugging Face Spaces compliance (uid 1000)
RUN useradd -m -u 1000 user
ENV HOME=/home/user
ENV PATH="/home/user/.local/bin:$PATH"

# Install Python requirements
COPY requirements-http.txt .
RUN pip install --no-cache-dir -r requirements-http.txt

# Copy source files
COPY api/ ./api/
COPY pipeline/ ./pipeline/
COPY frontend/public/dataset/demo-*.png ./frontend/public/dataset/
COPY app.py entrypoint.sh ./
RUN chmod +x entrypoint.sh

# Copy compiled frontend from Stage 1 into frontend/dist
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

# Create models cache directory owned by user
RUN mkdir -p /app/models && chown -R user:user /app

USER user

ENV PORT=7860
ENV PYTHONUNBUFFERED=1
EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD curl -f http://localhost:${PORT}/health || exit 1

CMD ["./entrypoint.sh"]
