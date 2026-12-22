# The transition-cost engine and its dashboard, for a later deployment. NOT deployed by this project.
# Build:  docker build -t transition-engine .
# Run:    docker run --rm -p 127.0.0.1:8765:8765 transition-engine      (publish on 127.0.0.1 only: the data behind it is licensed for the team's own work)
FROM python:3.10-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src ./src
COPY reference ./reference
COPY dashboard ./dashboard
COPY examples ./examples
COPY tests ./tests
COPY tools ./tools
RUN mkdir -p results/dashboard   # the saved runs are not in git; run tools/run_catalogue.py inside to fill the Test catalogue tab
ENV PYTHONUNBUFFERED=1 TRANSITION_PORT=8765
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8765/api/health')"
# inside the container the server must listen on all interfaces; the host maps it to 127.0.0.1 (see above)
CMD ["python", "dashboard/server.py", "--host", "0.0.0.0", "--allow-remote"]
