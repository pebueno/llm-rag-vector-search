"""Load the DataTalks.Club FAQ (all courses) and build a minsearch index."""
import requests
from minsearch import Index

FAQ_URL = "https://datatalks.club/faq"


def load_faq_data():
    response = requests.get(f"{FAQ_URL}/json/courses.json", timeout=30)
    response.raise_for_status()

    documents = []
    for course in response.json():
        course_response = requests.get(f'{FAQ_URL}{course["path"]}', timeout=30)
        course_response.raise_for_status()
        documents.extend(course_response.json())

    return documents


def build_index(documents):
    index = Index(
        text_fields=["question", "section", "answer"],
        keyword_fields=["course"],
    )
    index.fit(documents)
    return index
