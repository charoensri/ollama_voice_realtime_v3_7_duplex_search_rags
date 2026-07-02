#!/usr/bin/env python3
# test_harness_v3_7.py
# Automated test harness for Voice AI v3.7

import time
import requests
import json

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "llama3.2"

TEST_CASES = [
    {"name": "LLM basic", "input": "Explain microservices architecture", "expected_route": "llm"},
    {"name": "Wiki", "input": "What is Kubernetes", "expected_route": "wiki"},
    {"name": "Search", "input": "latest AI news", "expected_route": "search"},
    {"name": "RAG", "input": "summarise my document", "expected_route": "rag"},
    {"name": "Multi", "input": "compare my local docs with latest AI trends", "expected_route": "multi"}
]

def call_llm(prompt):
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "stream": False
    }
    r = requests.post(OLLAMA_URL, json=payload, timeout=60)
    return r.json().get("response", "")


def simulate_agent(text):
    low = text.lower()

    if "pdf" in low or "document" in low:
        return "rag"
    if "latest" in low or "news" in low:
        return "search"
    if "what is" in low or "who is" in low:
        return "wiki"
    if "compare" in low and "latest" in low:
        return "multi"

    return "llm"


def run_tests():
    print("\n=== Running Voice AI v3.7 Tests ===\n")

    results = []

    for test in TEST_CASES:
        print(f"[TEST] {test['name']}")

        start = time.time()

        route = simulate_agent(test['input'])
        response = call_llm(test['input'])

        latency = round(time.time() - start, 2)

        passed = route == test['expected_route']

        results.append({
            "name": test['name'],
            "passed": passed,
            "route": route,
            "latency": latency
        })

        print(f"  Input: {test['input']}")
        print(f"  Route: {route} | Expected: {test['expected_route']}")
        print(f"  Latency: {latency}s")
        print(f"  Result: {'PASS' if passed else 'FAIL'}")
        print("---")

    print("\n=== Summary ===")
    for r in results:
        print(r)


if __name__ == "__main__":
    run_tests()
