# Credential-free, offline verifier. verify.py only uses the standard library,
# so the grader needs no scientific runtime of its own.
FROM comp-chem-world-base
WORKDIR /app
RUN mkdir -p /app/final /tests
COPY . /tests/
ENV APP=/app \
    TESTS=/tests \
    LOGS=/logs/verifier \
    PYTHONDONTWRITEBYTECODE=1
