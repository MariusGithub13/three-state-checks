FROM python:3.12-slim

# Create a non-root user.
RUN useradd --create-home --shell /bin/bash demo

WORKDIR /app

# Copy dependency list and install.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy the project source.
COPY threestate/ ./threestate/
COPY apps/ ./apps/
COPY demo/ ./demo/

# Switch to non-root user.
USER demo

EXPOSE 8080

CMD ["python", "-m", "demo.server"]
