from bs4 import BeautifulSoup


def html_to_text_and_title(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html or '', 'html.parser')
    title_tag = soup.find(['title', 'h1'])
    title = title_tag.get_text(' ', strip=True) if title_tag else 'Untitled'

    for tag in soup(['script', 'style']):
        tag.decompose()

    text = soup.get_text('\n', strip=True)
    return text, title
