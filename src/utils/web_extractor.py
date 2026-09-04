import bs4
from langchain_community.document_loaders import WebBaseLoader

import src.config as cfg


class HTMLContentExtractor:
    def __init__(self, base_url):
        self.base_url = base_url

    @staticmethod
    def create_soup_strainer():
        """Create a BS4 Strainer with specified classes"""
        bs4_strainer = bs4.SoupStrainer(
            class_=("post-title", "post-header", "post-content")
        )
        return bs4_strainer

    @staticmethod
    def load_from_url(url, strainer):
        """Load documents from web URL using custom strainer"""
        loader = WebBaseLoader(web_paths=(url,), bs_kwargs={"parse_only": strainer})
        return loader.load()


def extrac_from_website(url, strainer=None, timeout=None):
    """
    Extract relevant content from a web page.

    Args:
        url (str): The base URL of the webpage
        strainer (bs4.SoupStrainer, optional): filtro de parseo. Si se omite,
            se parsea la página completa — el default anterior (hardcodeado a
            las clases CSS de un blog de demo) devolvía contenido casi vacío
            en cualquier otro sitio.
        timeout (int, optional): segundos para la petición HTTP. Por defecto
            cfg.AGENT_TOOL_TIMEOUT. Sin esto, una web lenta colgaba al agente
            indefinidamente: AGENT_RUN_TIMEOUT solo se comprueba entre pasos
            del grafo, nunca dentro de uno. Esto acota la petición HTTP, no
            garantiza la interrupción: Python no puede matar un hilo colgado
            a nivel C.

    Returns:
        list: List of documents containing extracted content
    """
    segundos = timeout if timeout is not None else cfg.AGENT_TOOL_TIMEOUT
    loader = WebBaseLoader(
        web_paths=(url,),
        bs_kwargs={"parse_only": strainer} if strainer else {},
        requests_kwargs={"timeout": segundos},
    )
    return loader.load()


# Ejemplo de uso (con el strainer específico de este blog de demo):
if __name__ == "__main__":
    example_url = "https://lilianweng.github.io/posts/2023-06-23-agent/"
    demo_strainer = HTMLContentExtractor.create_soup_strainer()
    documents = extrac_from_website(example_url, strainer=demo_strainer)
    print(" Documents extracted:", len(documents))

    assert len(documents) == 1
    print(f"Total characters: {len(documents[0].page_content)}")
    print(f"First 50 chars: {documents[0].page_content[:1000]}")
