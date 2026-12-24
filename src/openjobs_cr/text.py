"""Text helpers shared by the connectors."""

from html.parser import HTMLParser

# Tags that start a new block of text, so their words must not stick together.
BLOCK_TAGS = {"p", "br", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr"}


def html_to_text(content: str | None) -> str | None:
    """Turn HTML into plain text, one paragraph per line."""
    if not content:
        return None
    parser = _TextExtractor()
    parser.feed(content)
    lines = (line.strip() for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line) or None


class _TextExtractor(HTMLParser):
    """Collect the text of an HTML document and drop its tags."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)
