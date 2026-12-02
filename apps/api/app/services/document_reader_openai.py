"""Read financial documents through OpenAI's Responses API."""

import json
import logging
import time

import httpx

from app.config import Settings
from app.services.document_processing import ProcessedDocument
from app.services.document_reader import (
    INSTRUCTIONS,
    DocumentReader,
    DocumentReaderError,
    DocumentReading,
    _Chunk,
    parse_reading,
    reading_schema,
)

logger = logging.getLogger(__name__)

MAX_OUTPUT_TOKENS = 64_000
RETRIES = 2


class OpenAIDocumentReader(DocumentReader):
    def __init__(
        self,
        api_key: str,
        url: str,
        model: str,
        responses_options: dict,
        http: httpx.Client | None = None,
    ):
        self.api_key = api_key
        self.url = url
        self.model = model
        self.responses_options = responses_options
        self.http = http or httpx.Client(timeout=300)

    @classmethod
    def from_settings(cls, settings: Settings) -> "OpenAIDocumentReader":
        return cls(
            settings.openai_api_key,
            settings.responses_api_url,
            settings.financial_mapping_model,
            settings.responses_options(),
        )

    def build_chunks(
        self,
        payload: bytes,
        filename: str,
        processed: ProcessedDocument | None,
    ) -> list[_Chunk]:
        # Use the shared reader's PDF/image/text normalization. Convert its
        # provider-neutral chunks to the Responses API content format below.
        from app.services.document_reader import build_chunks

        return build_chunks(payload, filename, processed)

    def _read_chunk(self, chunk: _Chunk, index: int, total: int) -> DocumentReading:
        position = f"This is part {index} of {total}{f' ({chunk.label})' if chunk.label else ''}."
        prompt = f"{position}\nExtract the transactions and document facts."
        content = [_responses_content_part(part) for part in chunk.content]
        content.append({"type": "input_text", "text": prompt})
        body = {
            "model": self.model,
            **self.responses_options,
            "input": [
                {"role": "developer", "content": INSTRUCTIONS},
                {"role": "user", "content": content},
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "document_reading",
                    "strict": True,
                    "schema": reading_schema(),
                }
            },
            "max_output_tokens": MAX_OUTPUT_TOKENS,
        }
        data = self._post(body)
        text = _output_text(data)
        try:
            reading = json.loads(text)
        except json.JSONDecodeError as error:
            raise DocumentReaderError("The document reader's answer was incomplete.") from error
        return parse_reading(
            reading,
            model=f"openai:{data.get('model') or self.model}",
            page_offset=chunk.page_offset,
            source_pages=chunk.source_pages,
            truncated=data.get("status") == "incomplete",
        )

    def _post(self, body: dict) -> dict:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        for attempt in range(RETRIES + 1):
            try:
                response = self.http.post(self.url, json=body, headers=headers)
            except httpx.HTTPError as error:
                logger.warning("OpenAI document read failed: %s", type(error).__name__)
                raise DocumentReaderError("The document reader is unavailable.") from error
            if response.status_code in (429, 500, 502, 503) and attempt < RETRIES:
                time.sleep(min(float(response.headers.get("retry-after") or 2 ** (attempt + 1)), 30))
                continue
            if response.status_code >= 400:
                logger.warning("OpenAI document read failed: HTTP %s", response.status_code)
                raise DocumentReaderError("The document reader is unavailable.")
            try:
                return response.json()
            except ValueError as error:
                raise DocumentReaderError("The document reader returned an invalid response.") from error
        raise DocumentReaderError("The document reader is unavailable.")


def _responses_content_part(part: dict) -> dict:
    if part.get("type") == "document":
        source = part.get("source") or {}
        encoded = source.get("data")
        if source.get("type") != "base64" or not isinstance(encoded, str):
            raise DocumentReaderError("The document could not be prepared for reading.")
        return {
            "type": "input_file",
            "filename": "document.pdf",
            "file_data": f"data:{source.get('media_type', 'application/pdf')};base64,{encoded}",
            "detail": "high",
        }
    if part.get("type") == "image":
        source = part.get("source") or {}
        encoded = source.get("data")
        if source.get("type") != "base64" or not isinstance(encoded, str):
            raise DocumentReaderError("The image could not be prepared for reading.")
        media_type = source.get("media_type", "image/jpeg")
        return {
            "type": "input_image",
            "image_url": f"data:{media_type};base64,{encoded}",
            "detail": "high",
        }
    if part.get("type") == "text" and isinstance(part.get("text"), str):
        return {"type": "input_text", "text": part["text"]}
    raise DocumentReaderError("The document contains an unsupported content type.")


def _output_text(response: dict) -> str:
    if isinstance(response.get("output_text"), str):
        return response["output_text"]
    for output in response.get("output", []):
        for content in output.get("content", []):
            if content.get("type") == "refusal":
                raise DocumentReaderError("The document reader declined this document.")
            if content.get("type") == "output_text" and isinstance(content.get("text"), str):
                return content["text"]
    raise DocumentReaderError("The document reader returned no answer.")
