"""Read-only local workload; use disposable databases and test tokens."""
import os

from locust import HttpUser, between, task, events

TARGET = "http://127.0.0.1:8080"
TOKENS = [t.strip() for t in os.getenv("DOCSBEE_LOAD_TEST_TOKENS", "").split(",") if t.strip()]


@events.test_start.add_listener
def validate_target(environment, **kwargs):
    if environment.host != TARGET or not TOKENS:
        raise RuntimeError("Use the exact local host and provide disposable test access tokens")


class DocsBeeUser(HttpUser):
    host = TARGET
    wait_time = between(1, 3)

    def on_start(self):
        if self.environment.host != TARGET or not TOKENS:
            raise RuntimeError("Local test configuration required")
        import random
        self.client.headers.update({"Authorization": "Bearer " + random.choice(TOKENS)})

    def read(self, path, name):
        if self.environment.host != TARGET:
            raise RuntimeError("Non-local target prohibited")
        with self.client.get(path, name=name, allow_redirects=False, timeout=15, catch_response=True) as response:
            if response.status_code != 200:
                response.failure("Unexpected HTTP status: " + str(response.status_code))
            else:
                try:
                    response.json()
                except ValueError:
                    response.failure("Invalid JSON")

    @task(4)
    def documents(self):
        self.read("/api/documents/?scope=my&page=1&page_size=10", "documents")

    @task(3)
    def clients(self):
        self.read("/api/clients/?page=1&page_size=10&archived=active", "clients")

    @task(3)
    def cases(self):
        self.read("/api/cases?page=1&page_size=10&archived=active&status=active", "cases")

    @task(2)
    def payments(self):
        self.read("/api/payments/summary", "payment summary")
        self.read("/api/payments/transactions?page=1&page_size=10", "transactions")

    @task(1)
    def preferences(self):
        self.read("/api/preferences/", "preferences")
