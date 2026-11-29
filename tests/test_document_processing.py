import sys
from io import BytesIO
from types import ModuleType

import pytest
from cryptography.fernet import Fernet
from quart.datastructures import FileStorage

import app as app_module
from mongo_table_connecters import document_processing as storage
from prepdocslib import documentprocessing
from prepdocslib.blobmanager import BlobManager
from prepdocslib.page import Page
from prepdocslib.parser import Parser
from prepdocslib.textsplitter import SentenceTextSplitter


class NamedBytesIO(BytesIO):
    name = "sample.pdf"


class NamedDocxIO(BytesIO):
    name = "sample.docx"


class StubParser(Parser):
    def __init__(self, name: str):
        self.name = name

    async def parse(self, content):
        yield Page(0, 0, self.name)


def test_provider_and_profile_validation(monkeypatch):
    provider = storage.normalize_provider({"name": "Local Docling", "provider_type": "docling", "config": {"endpoint": "http://docling:5001"}})
    assert provider["provider_type"] == "docling"
    monkeypatch.setattr(storage, "get_provider", lambda provider_id: {"_id": provider_id})
    profile = storage.normalize_profile({"name": "Scanned documents", "provider_id": "docling-1", "file_types": [".pdf", ".png"], "languages": ["th", "en"], "is_default": True})
    assert profile["file_types"] == [".pdf", ".png"]
    assert profile["is_default"] is True


def test_builtin_cpu_provider_exposes_compact_safe_capabilities():
    provider = storage.serialize_provider(
        {
            "_id": storage.BUILTIN_CPU_PROVIDER_ID,
            "name": "Built-in Document Processor (CPU)",
            "provider_type": "builtin_cpu",
            "config": {"endpoint": "http://docling:5001"},
            "enabled": True,
            "system_managed": True,
        }
    )

    assert provider["display"]["summary"] == "PDF, scanned PDF, Office, images, and text files"
    assert ".pdf" in provider["display"]["supported_types"]
    assert ".csv" in provider["display"]["supported_types"]
    assert provider["display"]["badges"] == ["CPU", "No GPU required"]
    assert "credentials_ciphertext" not in provider


@pytest.mark.asyncio
async def test_builtin_cpu_parser_uses_embedded_pdf_text_before_ocr():
    parser = documentprocessing.BuiltInCPUParser(
        StubParser("machine-readable text"),
        {"execution_mode": "service", "endpoint": "http://docling:5001"},
    )
    parser.docling_parser = StubParser("unexpected OCR")

    pages = [page async for page in parser.parse(NamedBytesIO(b"pdf"))]

    assert [page.text for page in pages] == ["machine-readable text"]


@pytest.mark.asyncio
async def test_builtin_cpu_parser_falls_back_to_ocr_for_scanned_pdf():
    parser = documentprocessing.BuiltInCPUParser(
        StubParser("   "),
        {"execution_mode": "service", "endpoint": "http://docling:5001"},
    )
    parser.docling_parser = StubParser("recognized scan")

    pages = [page async for page in parser.parse(NamedBytesIO(b"pdf"))]

    assert [page.text for page in pages] == ["recognized scan"]


class FakeProfileCollection:
    def __init__(self):
        self.items = {}

    def update_many(self, query, update):
        return None

    def update_one(self, query, update, upsert=False):
        item_id = query["_id"]
        if "$setOnInsert" in update and item_id not in self.items:
            self.items[item_id] = dict(update["$setOnInsert"])
        elif "$set" in update and item_id in self.items:
            self.items[item_id].update(update["$set"])
        return None

    def find_one(self, query):
        return self.items.get(query["_id"])

    def insert_one(self, item):
        self.items[item["_id"]] = dict(item)


class FakeProviderCollection:
    def __init__(self, items=None):
        self.items = {item["_id"]: dict(item) for item in (items or [])}

    def update_one(self, query, update, upsert=False):
        item_id = query["_id"]
        if item_id not in self.items:
            assert upsert
            self.items[item_id] = dict(update.get("$setOnInsert") or {})
        self.items[item_id].update(update.get("$set") or {})

    def find_one(self, query):
        item = self.items.get(query.get("_id"))
        if not item:
            return None
        if query.get("delete_at") is None and item.get("delete_at") is not None:
            return None
        return item


class EmptyReferenceCollection:
    def find_one(self, _query):
        return None


def test_system_provider_upgrade_preserves_existing_provider_id_and_state(monkeypatch):
    collection = FakeProviderCollection(
        [
            {
                "_id": storage.BUILTIN_CPU_PROVIDER_ID,
                "name": "Local text extraction",
                "provider_type": "local_text",
                "enabled": False,
            },
            {
                "_id": "system-azure-document-intelligence",
                "name": "Azure Document Intelligence (system)",
                "provider_type": "azure_document_intelligence",
                "enabled": True,
                "system_managed": True,
                "delete_at": None,
            },
        ]
    )
    monkeypatch.setattr(storage, "providers_collection", collection)
    monkeypatch.setattr(storage, "profiles_collection", EmptyReferenceCollection())

    storage.ensure_system_providers(has_azure=True)

    builtin = collection.items[storage.BUILTIN_CPU_PROVIDER_ID]
    assert builtin["name"] == "Built-in Document Processor (CPU)"
    assert builtin["provider_type"] == "builtin_cpu"
    assert builtin["enabled"] is True
    assert builtin["system_managed"] is True
    azure = collection.items["system-azure-document-intelligence"]
    assert azure["enabled"] is False
    assert azure["delete_at"] is not None


def test_upload_system_fallback_records_builtin_cpu_provider(monkeypatch):
    monkeypatch.setenv("BUILTIN_DOCUMENT_PROCESSOR_ENDPOINT", "http://docling:5001")
    monkeypatch.setattr(
        app_module,
        "resolve_processing_route",
        lambda **_kwargs: {
            "source": "system_fallback",
            "status": "fallback",
            "profile": None,
            "provider": None,
        },
    )
    context = {"scope": "personal"}

    route = app_module._resolve_upload_route("scan.pdf", context)

    assert route["provider"]["_id"] == storage.BUILTIN_CPU_PROVIDER_ID
    assert route["provider"]["provider_type"] == "builtin_cpu"


def test_profile_creation_is_idempotent_for_same_request_id(monkeypatch):
    collection = FakeProfileCollection()
    monkeypatch.setattr(storage, "profiles_collection", collection)
    request_id = "00ec4e94-1e98-4bc5-8a7a-982f33c6b7af"
    data = {
        "name": "PowerPoint",
        "provider_id": "docling-1",
        "file_types": [".pptx"],
        "languages": ["th", "en"],
        "extract_tables": True,
        "is_default": False,
        "enabled": True,
    }
    first = storage.save_profile(data, create_id=request_id)
    second = storage.save_profile(data, create_id=request_id)
    assert first["_id"] == second["_id"] == request_id
    assert len(collection.items) == 1


def test_routing_rule_validation_and_conflict(monkeypatch):
    monkeypatch.setattr(storage, "get_profile", lambda profile_id: {"_id": profile_id})
    rule = storage.normalize_routing_rule(
        {
            "name": "Global PDFs",
            "scope": "global",
            "file_types": [".PDF"],
            "profile_id": "profile-1",
            "priority": 80,
            "fallback_behavior": "continue",
        }
    )
    assert rule["file_types"] == [".pdf"]
    with pytest.raises(ValueError, match="conflicts"):
        storage.validate_routing_rule_conflicts(
            rule,
            [{"_id": "existing", **rule, "name": "Existing global PDFs"}],
        )


def _install_route_data(monkeypatch, rules, unavailable_profiles=()):
    profiles = {
        profile_id: {
            "_id": profile_id,
            "provider_id": f"provider-{profile_id}",
            "file_types": [".pdf"],
            "enabled": profile_id not in unavailable_profiles,
        }
        for profile_id in {str(rule["profile_id"]) for rule in rules}
    }
    monkeypatch.setattr(storage, "list_routing_rules", lambda enabled_only=False: rules)
    monkeypatch.setattr(storage, "get_profile", lambda profile_id: profiles.get(profile_id))
    monkeypatch.setattr(
        storage,
        "get_provider",
        lambda provider_id: {"_id": provider_id, "provider_type": "docling", "enabled": True},
    )
    monkeypatch.setattr(storage, "get_default_profile", lambda extension: None)


def test_route_precedence_team_scope_and_all(monkeypatch):
    rules = [
        {"_id": "all", "name": "All", "scope": "all", "team_id": "", "file_types": [".pdf"], "profile_id": "all-profile", "priority": 100, "enabled": True},
        {"_id": "global", "name": "Global", "scope": "global", "team_id": "", "file_types": [".pdf"], "profile_id": "global-profile", "priority": 80, "enabled": True},
        {"_id": "finance", "name": "Finance", "scope": "team", "team_id": "finance", "file_types": [".pdf"], "profile_id": "finance-profile", "priority": 70, "enabled": True},
    ]
    _install_route_data(monkeypatch, rules)
    assert storage.resolve_processing_route(file_extension=".pdf", scope="global")["rule"]["_id"] == "global"
    assert storage.resolve_processing_route(file_extension=".pdf", scope="team", team_id="finance")["rule"]["_id"] == "finance"
    assert storage.resolve_processing_route(file_extension=".pdf", scope="personal")["rule"]["_id"] == "all"


def test_route_exact_file_type_precedes_wildcard(monkeypatch):
    rules = [
        {"_id": "wildcard", "name": "Wildcard", "scope": "all", "team_id": "", "file_types": ["*"], "profile_id": "wildcard-profile", "priority": 1000, "enabled": True},
        {"_id": "pdf", "name": "PDF", "scope": "all", "team_id": "", "file_types": [".pdf"], "profile_id": "pdf-profile", "priority": 10, "enabled": True},
    ]
    _install_route_data(monkeypatch, rules)
    assert storage.resolve_processing_route(file_extension=".pdf", scope="personal")["rule"]["_id"] == "pdf"


def test_route_unavailable_profile_continue_and_error(monkeypatch):
    rules = [
        {"_id": "missing", "name": "Missing", "scope": "all", "team_id": "", "file_types": [".pdf"], "profile_id": "missing-profile", "priority": 100, "enabled": True, "fallback_behavior": "continue"},
        {"_id": "working", "name": "Working", "scope": "all", "team_id": "", "file_types": [".pdf"], "profile_id": "working-profile", "priority": 90, "enabled": True},
    ]
    _install_route_data(monkeypatch, rules, unavailable_profiles={"missing-profile"})
    route = storage.resolve_processing_route(file_extension=".pdf", scope="personal")
    assert route["rule"]["_id"] == "working"
    rules[0]["fallback_behavior"] = "error"
    route = storage.resolve_processing_route(file_extension=".pdf", scope="personal")
    assert route["status"] == "error"
    assert route["rule"]["_id"] == "missing"


def test_explicit_override_must_support_extension(monkeypatch):
    monkeypatch.setattr(
        storage,
        "get_profile",
        lambda profile_id: {"_id": profile_id, "provider_id": "provider-1", "file_types": [".png"], "enabled": True},
    )
    monkeypatch.setattr(storage, "get_provider", lambda provider_id: {"_id": provider_id, "enabled": True})
    route = storage.resolve_processing_route(
        file_extension=".pdf", scope="personal", explicit_profile_id="profile-1"
    )
    assert route["status"] == "error"


def test_router_preserves_existing_fallback(monkeypatch):
    azure = StubParser("azure")
    router = documentprocessing.ManagedDocumentParser({".pdf": azure, "default": azure, "azure_document_intelligence": azure, "local_text": StubParser("local")})
    monkeypatch.setattr(documentprocessing, "get_default_profile", lambda extension: None)
    parser = router.select_parser(NamedBytesIO(b"pdf"))
    assert isinstance(parser, documentprocessing.ProcessingMetadataParser)
    assert parser.parser is azure
    assert parser.processing_metadata == {"provider": "Local Text", "profile": ""}


def test_router_selects_docling_profile(monkeypatch):
    router = documentprocessing.ManagedDocumentParser({".pdf": StubParser("azure"), "default": None, "local_text": StubParser("local")})
    monkeypatch.setattr(documentprocessing, "get_default_profile", lambda extension: {"name": "Scanned PDFs", "provider_id": "docling-1", "languages": ["th", "en"], "extract_tables": False})
    monkeypatch.setattr(documentprocessing, "get_provider", lambda provider_id: {"name": "Local Docling", "provider_type": "docling", "enabled": True, "config": {"execution_mode": "service", "endpoint": "http://docling:5001"}})
    parser = router.select_parser(NamedBytesIO(b"pdf"))
    assert isinstance(parser, documentprocessing.ProcessingMetadataParser)
    assert isinstance(parser.parser, documentprocessing.DoclingParser)
    assert parser.parser.config["languages"] == ["th", "en"]
    assert parser.parser.config["extract_tables"] is False
    assert parser.processing_metadata == {"provider": "Local Docling", "profile": "Scanned PDFs"}


def test_router_uses_routing_context(monkeypatch):
    router = documentprocessing.ManagedDocumentParser({".pdf": StubParser("azure"), "default": None})
    monkeypatch.setattr(
        documentprocessing,
        "resolve_processing_route",
        lambda **kwargs: {
            "status": "matched",
            "profile": {"name": "Team PDFs", "languages": ["en"], "extract_tables": True},
            "provider": {
                "name": "Docling Serve",
                "provider_type": "docling",
                "config": {"execution_mode": "service", "endpoint": "http://docling:5001"},
            },
        },
    )
    parser = router.select_parser(
        NamedBytesIO(b"pdf"),
        routing_context={"scope": "team", "team_id": "finance", "explicit_profile_id": ""},
    )
    assert isinstance(parser, documentprocessing.ProcessingMetadataParser)
    assert isinstance(parser.parser, documentprocessing.DoclingParser)


def test_docling_provider_requires_valid_service_endpoint():
    with pytest.raises(ValueError, match="HTTP"):
        storage.normalize_provider({"name": "Docling", "provider_type": "docling", "config": {"execution_mode": "service", "endpoint": "docling:5001"}})


def test_docling_provider_encrypts_required_api_key(monkeypatch):
    monkeypatch.setenv("APP_DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    provider = storage.normalize_provider(
        {
            "name": "Protected Docling",
            "provider_type": "docling",
            "config": {
                "execution_mode": "service",
                "endpoint": "https://docling.example.com",
                "auth_type": "api_key",
            },
            "credentials": "docling-secret",
        }
    )

    assert provider["config"]["api_key_header"] == "X-Api-Key"
    assert storage.decrypt_provider_credentials(provider) == "docling-secret"
    assert storage.serialize_provider(provider)["has_credentials"] is True
    assert "credentials_ciphertext" not in storage.serialize_provider(provider)


def test_docling_provider_rejects_missing_api_key():
    with pytest.raises(ValueError, match="API key is required"):
        storage.normalize_provider(
            {
                "name": "Protected Docling",
                "provider_type": "docling",
                "config": {
                    "execution_mode": "service",
                    "endpoint": "https://docling.example.com",
                    "auth_type": "api_key",
                },
            }
        )


@pytest.mark.parametrize("suffix", ["", "/", "/health", "/ready", "/docs", "/ui"])
def test_docling_endpoint_is_normalized_to_service_base(suffix):
    assert storage.normalize_docling_endpoint(f"http://docling:5001{suffix}") == "http://docling:5001"


def test_google_provider_encrypts_credentials(monkeypatch):
    monkeypatch.setenv("APP_DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    credentials = {"client_email": "ocr@example.iam.gserviceaccount.com", "private_key": "secret"}
    provider = storage.normalize_provider(
        {
            "name": "Google OCR",
            "provider_type": "google_document_ai",
            "config": {"project_id": "demo", "location": "us", "processor_id": "processor-1"},
            "credentials": credentials,
        }
    )
    assert provider["credentials_ciphertext"] != str(credentials)
    assert "credentials_ciphertext" not in storage.serialize_provider(provider)
    assert storage.serialize_provider(provider)["has_credentials"] is True
    assert "ocr@example" in storage.decrypt_provider_credentials(provider)


def test_generic_ocr_provider_normalizes_mapping():
    provider = storage.normalize_provider(
        {
            "name": "Internal OCR",
            "provider_type": "generic_ocr_api",
            "config": {
                "endpoint": "http://ocr-api:8000/",
                "request_mode": "base64_json",
                "response_mapping": {"pages_path": "result.pages", "text_path": "content"},
            },
        }
    )
    assert provider["config"]["endpoint"] == "http://ocr-api:8000"
    assert provider["config"]["response_mapping"]["pages_path"] == "result.pages"
    assert provider["config"]["response_mapping"]["text_path"] == "content"


@pytest.mark.parametrize(
    ("provider_type", "parser_type"),
    [
        ("generic_ocr_api", documentprocessing.GenericOCRAPIParser),
        ("paddleocr", documentprocessing.PaddleOCRAPIParser),
        ("google_document_ai", documentprocessing.GoogleDocumentAIParser),
    ],
)
def test_router_selects_remote_ocr_adapters(monkeypatch, provider_type, parser_type):
    router = documentprocessing.ManagedDocumentParser({".pdf": StubParser("azure"), "default": None})
    monkeypatch.setattr(documentprocessing, "get_default_profile", lambda extension: {"provider_id": "ocr-1"})
    monkeypatch.setattr(
        documentprocessing,
        "get_provider",
        lambda provider_id: {"name": "OCR", "provider_type": provider_type, "enabled": True, "config": {}},
    )
    parser = router.select_parser(NamedBytesIO(b"pdf"))
    assert isinstance(parser, documentprocessing.ProcessingMetadataParser)
    assert isinstance(parser.parser, parser_type)


@pytest.mark.asyncio
async def test_processing_metadata_parser_attaches_safe_profile_context():
    parser = documentprocessing.ProcessingMetadataParser(
        StubParser("content"), provider="Internal OCR", profile="Invoices"
    )

    pages = [page async for page in parser.parse(NamedBytesIO(b"pdf"))]

    assert pages[0].metadata == {"provider": "Internal OCR", "profile": "Invoices"}


def test_generic_response_path_and_page_metadata():
    payload = {"result": {"pages": [{"page": 2, "content": "hello", "score": 0.9}]}}
    item = documentprocessing._path_value(payload, "result.pages.0")
    assert item["content"] == "hello"
    page = Page(1, 0, "hello", metadata={"confidence": 0.9})
    assert page.metadata["confidence"] == 0.9


def test_google_processor_resource_and_text_anchor():
    parser = documentprocessing.GoogleDocumentAIParser(
        {
            "config": {
                "project_id": "project-1",
                "location": "asia-southeast1",
                "processor_id": "processor-1",
                "processor_version": "v2",
            }
        }
    )
    assert parser._processor_name().endswith("/processorVersions/v2")
    assert parser._api_endpoint() == "https://asia-southeast1-documentai.googleapis.com"
    assert parser._anchor_text("hello world", {"textAnchor": {"textSegments": [{"startIndex": "6", "endIndex": "11"}]}}) == "world"


class FakeHTTPResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def json(self, content_type=None):
        return self.payload


class FakeHTTPSession:
    payload = {}

    def __init__(self, *args, **kwargs):
        self.request = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    def post(self, url, **kwargs):
        self.request = (url, kwargs)
        return FakeHTTPResponse(self.payload)


def test_docling_structured_output_preserves_page_provenance_and_tables():
    document = {
        "body": {
            "children": [
                {"$ref": "#/texts/0"},
                {"$ref": "#/texts/1"},
                {"$ref": "#/tables/0"},
            ]
        },
        "texts": [
            {"label": "text", "text": "First page", "prov": [{"page_no": 1}]},
            {"label": "text", "text": "Third page", "prov": [{"page_no": 3}]},
        ],
        "tables": [
            {
                "label": "table",
                "prov": [{"page_no": 3}],
                "data": {"grid": [[{"text": "Item"}, {"text": "Total"}], [{"text": "A"}, {"text": "10"}]]},
            }
        ],
    }

    pages = documentprocessing._docling_pages(document)

    assert [page.page_num for page in pages] == [0, 2]
    assert pages[1].offset == len(pages[0].text)
    assert "Third page" in pages[1].text
    assert "| Item | Total |" in pages[1].text
    assert pages[1].metadata["tables"] == ["| Item | Total |\n| --- | --- |\n| A | 10 |"]
    assert BlobManager.sourcepage_from_file_page("report.pdf", pages[1].page_num) == "report.pdf#page=3"


def test_docling_page_numbers_survive_chunking():
    pages = documentprocessing._docling_pages(
        {
            "body": {"children": [{"$ref": "#/texts/0"}, {"$ref": "#/texts/1"}]},
            "texts": [
                {"text": "First sentence. " * 100, "prov": [{"page_no": 1}]},
                {"text": "Third sentence. " * 100, "prov": [{"page_no": 3}]},
            ],
        }
    )

    chunks = list(SentenceTextSplitter().split_pages(pages))

    assert {chunk.page_num for chunk in chunks} == {0, 2}


@pytest.mark.asyncio
async def test_docling_service_uses_structured_pages(monkeypatch):
    FakeHTTPSession.payload = {
        "document": {
            "md_content": "legacy markdown",
            "json_content": {
                "body": {"children": [{"$ref": "#/texts/0"}, {"$ref": "#/texts/1"}]},
                "texts": [
                    {"text": "Page one", "prov": [{"page_no": 1}]},
                    {"text": "Page two", "prov": [{"page_no": 2}]},
                ],
            },
        }
    }
    monkeypatch.setattr(documentprocessing.aiohttp, "ClientSession", FakeHTTPSession)
    parser = documentprocessing.DoclingParser(
        {"execution_mode": "service", "endpoint": "http://docling:5001", "extract_tables": True}
    )

    pages = [page async for page in parser.parse(NamedBytesIO(b"pdf"))]

    assert [page.page_num for page in pages] == [0, 1]
    assert [page.text.strip() for page in pages] == ["Page one", "Page two"]


@pytest.mark.asyncio
async def test_docling_service_sends_encrypted_api_key(monkeypatch):
    class HeaderCapturingSession(FakeHTTPSession):
        headers = {}

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.__class__.headers = kwargs.get("headers") or {}

    monkeypatch.setenv("APP_DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    provider = storage.normalize_provider(
        {
            "name": "Protected Docling",
            "provider_type": "docling",
            "config": {
                "execution_mode": "service",
                "endpoint": "https://docling.example.com",
                "auth_type": "api_key",
            },
            "credentials": "docling-secret",
        }
    )
    HeaderCapturingSession.payload = {"document": {"md_content": "protected text"}}
    monkeypatch.setattr(documentprocessing.aiohttp, "ClientSession", HeaderCapturingSession)

    pages = [page async for page in documentprocessing.DoclingParser(provider).parse(NamedBytesIO(b"pdf"))]

    assert pages[0].text == "protected text"
    assert HeaderCapturingSession.headers == {"X-Api-Key": "docling-secret"}


@pytest.mark.asyncio
async def test_docling_service_skips_ocr_for_office_documents(monkeypatch):
    class FormCapturingSession(FakeHTTPSession):
        form = None

        def post(self, url, **kwargs):
            self.__class__.form = kwargs["data"]
            return super().post(url, **kwargs)

    FormCapturingSession.payload = {"document": {"md_content": "office text"}}
    monkeypatch.setattr(documentprocessing.aiohttp, "ClientSession", FormCapturingSession)
    parser = documentprocessing.DoclingParser(
        {
            "execution_mode": "service",
            "endpoint": "http://docling:5001",
            "languages": ["th", "en"],
        }
    )

    pages = [page async for page in parser.parse(NamedDocxIO(b"docx"))]
    fields = {metadata["name"]: value for metadata, _headers, value in FormCapturingSession.form._fields}

    assert pages[0].text == "office text"
    assert fields["do_ocr"] == "false"
    assert "ocr_lang" not in fields


@pytest.mark.asyncio
async def test_docling_service_keeps_markdown_fallback(monkeypatch):
    FakeHTTPSession.payload = {"document": {"md_content": "legacy markdown"}}
    monkeypatch.setattr(documentprocessing.aiohttp, "ClientSession", FakeHTTPSession)
    parser = documentprocessing.DoclingParser(
        {"execution_mode": "service", "endpoint": "http://docling:5001", "extract_tables": True}
    )

    pages = [page async for page in parser.parse(NamedBytesIO(b"pdf"))]

    assert len(pages) == 1
    assert pages[0].page_num == 0
    assert pages[0].text == "legacy markdown"


@pytest.mark.asyncio
async def test_docling_service_retries_markdown_when_json_format_is_rejected(monkeypatch):
    class NegotiatingSession:
        responses = [
            (422, {"detail": "JSON output is not supported"}),
            (200, {"document": {"md_content": "compatible markdown"}}),
        ]
        call_count = 0

        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def post(self, url, **kwargs):
            status, payload = self.responses[self.call_count]
            self.__class__.call_count += 1
            return FakeHTTPResponse(payload, status=status)

    monkeypatch.setattr(documentprocessing.aiohttp, "ClientSession", NegotiatingSession)
    parser = documentprocessing.DoclingParser(
        {"execution_mode": "service", "endpoint": "http://docling:5001", "extract_tables": True}
    )

    pages = [page async for page in parser.parse(NamedBytesIO(b"pdf"))]

    assert NegotiatingSession.call_count == 2
    assert pages[0].page_num == 0
    assert pages[0].text == "compatible markdown"


def test_embedded_docling_uses_structured_pages(monkeypatch):
    class FakeDocument:
        def export_to_dict(self):
            return {
                "body": {"children": [{"$ref": "#/texts/0"}]},
                "texts": [{"text": "Embedded page two", "prov": [{"page_no": 2}]}],
            }

    class FakeDocumentConverter:
        def convert(self, path):
            return type("ConversionResult", (), {"document": FakeDocument()})()

    docling_module = ModuleType("docling")
    converter_module = ModuleType("docling.document_converter")
    converter_module.DocumentConverter = FakeDocumentConverter
    monkeypatch.setitem(sys.modules, "docling", docling_module)
    monkeypatch.setitem(sys.modules, "docling.document_converter", converter_module)

    pages = documentprocessing.DoclingParser._convert(NamedBytesIO(b"pdf"))

    assert len(pages) == 1
    assert pages[0].page_num == 1
    assert pages[0].text.strip() == "Embedded page two"


@pytest.mark.asyncio
async def test_generic_ocr_parser_normalizes_pages(monkeypatch):
    FakeHTTPSession.payload = {
        "result": {"pages": [{"number": 1, "content": "first page", "tables": [{"name": "items"}], "score": 0.95}]}
    }
    monkeypatch.setattr(documentprocessing.aiohttp, "ClientSession", FakeHTTPSession)
    parser = documentprocessing.GenericOCRAPIParser(
        {
            "name": "Internal OCR",
            "config": {
                "endpoint": "http://ocr-api:8000",
                "process_path": "/ocr",
                "request_mode": "base64_json",
                "file_field": "file",
                "response_mapping": {
                    "pages_path": "result.pages",
                    "text_path": "content",
                    "page_number_path": "number",
                    "tables_path": "tables",
                    "confidence_path": "score",
                },
            },
        }
    )
    pages = [page async for page in parser.parse(NamedBytesIO(b"pdf"))]
    assert pages[0].page_num == 0
    assert "first page" in pages[0].text
    assert pages[0].metadata["confidence"] == 0.95


@pytest.mark.asyncio
async def test_paddleocr_parser_reads_official_response(monkeypatch):
    FakeHTTPSession.payload = {
        "result": {
            "ocrResults": [
                {"prunedResult": {"rec_texts": ["hello", "world"], "rec_scores": [0.8, 1.0]}}
            ]
        }
    }
    monkeypatch.setattr(documentprocessing.aiohttp, "ClientSession", FakeHTTPSession)
    parser = documentprocessing.PaddleOCRAPIParser(
        {"name": "Paddle", "config": {"endpoint": "http://paddleocr:8080", "process_path": "/ocr"}}
    )
    pages = [page async for page in parser.parse(NamedBytesIO(b"pdf"))]
    assert pages[0].text == "hello\nworld"
    assert pages[0].metadata["confidence"] == pytest.approx(0.9)


@pytest.mark.asyncio
async def test_router_local_text_parser(monkeypatch):
    local = StubParser("local")
    router = documentprocessing.ManagedDocumentParser({".pdf": StubParser("azure"), "default": None, "local_text": local})
    monkeypatch.setattr(documentprocessing, "get_default_profile", lambda extension: {"provider_id": "local-text"})
    monkeypatch.setattr(documentprocessing, "get_provider", lambda provider_id: {"provider_type": "local_text", "enabled": True})
    pages = [page async for page in router.parse(NamedBytesIO(b"pdf"))]
    assert pages[0].text == "local"


@pytest.mark.asyncio
async def test_document_processing_management_requires_system_admin(auth_client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "get_user_by_ad_email",
        lambda username: {"active": True, "is_sys_admin": False},
    )
    response = await auth_client.get(
        "/document_processing/providers", headers={"Authorization": "Bearer test"}
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_upload_options_hide_manual_profiles_from_non_admin(auth_client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "get_user_by_ad_email",
        lambda username: {"active": True, "is_sys_admin": False},
    )
    response = await auth_client.get(
        "/document_processing/upload-options", headers={"Authorization": "Bearer test"}
    )
    assert response.status_code == 200
    assert await response.get_json() == {"can_override": False, "profiles": []}


@pytest.mark.asyncio
async def test_personal_upload_rejects_unauthorized_profile_override(auth_client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "get_user_by_ad_email",
        lambda username: {"active": True, "is_sys_admin": False},
    )
    response = await auth_client.post(
        "/upload",
        headers={"Authorization": "Bearer test"},
        form={"processing_profile_id": "profile-1"},
        files={"file": FileStorage(BytesIO(b"content"), filename="sample.pdf")},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_profile_save_replays_same_create_request_without_duplicate(auth_client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "get_user_by_ad_email",
        lambda username: {"active": True, "is_sys_admin": True},
    )
    monkeypatch.setattr(storage, "get_provider", lambda provider_id: {"_id": provider_id, "config": {}})
    monkeypatch.setattr(app_module, "get_document_provider", lambda provider_id: {"_id": provider_id, "config": {}})
    profiles = []
    monkeypatch.setattr(app_module, "list_document_profiles", lambda: list(profiles))

    def fake_save(data, profile_id="", create_id=""):
        item = {"_id": create_id, **data}
        profiles.append(item)
        return item

    monkeypatch.setattr(app_module, "save_document_profile", fake_save)
    payload = {
        "client_request_id": "00ec4e94-1e98-4bc5-8a7a-982f33c6b7af",
        "name": "PowerPoint",
        "provider_id": "docling-1",
        "file_types": [".pptx"],
        "languages": ["th", "en"],
    }
    first = await auth_client.post(
        "/document_processing/profiles/save",
        headers={"Authorization": "Bearer test"},
        json=payload,
    )
    second = await auth_client.post(
        "/document_processing/profiles/save",
        headers={"Authorization": "Bearer test"},
        json=payload,
    )
    assert first.status_code == second.status_code == 200
    assert (await first.get_json())["profile"]["_id"] == payload["client_request_id"]
    assert (await second.get_json())["profile"]["_id"] == payload["client_request_id"]
    assert len(profiles) == 1


@pytest.mark.asyncio
async def test_profile_save_rejects_duplicate_name_with_new_request(auth_client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "get_user_by_ad_email",
        lambda username: {"active": True, "is_sys_admin": True},
    )
    monkeypatch.setattr(storage, "get_provider", lambda provider_id: {"_id": provider_id, "config": {}})
    monkeypatch.setattr(
        app_module,
        "list_document_profiles",
        lambda: [{"_id": "existing", "name": "PowerPoint", "provider_id": "docling-1"}],
    )
    response = await auth_client.post(
        "/document_processing/profiles/save",
        headers={"Authorization": "Bearer test"},
        json={
            "client_request_id": "eeb04512-ee04-48a4-8637-2b7357686c82",
            "name": " powerpoint ",
            "provider_id": "docling-1",
            "file_types": [".pptx"],
            "languages": ["en"],
        },
    )
    assert response.status_code == 409
    assert "already exists" in (await response.get_json())["error"]
