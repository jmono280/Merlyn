import subprocess
import src.config as cfg
import os
from src.utils.ollama_host import api, host_activo

class ModelManager:
    """Gestor de modelos para el sistema"""

    def __init__(self, provider=None):
        """Inicializa el gestor de modelos con una lista vacía."""
        self.models = []
        self.provider = provider or cfg.LLM_PROVIDER
        # None: aun no se consulto OpenRouter. True: la ultima consulta
        # trajo el catalogo en vivo. False: fallo y se sirvio el fallback
        # fijo de cfg.OPENROUTER_MODELS. La vista lo lee para avisar
        # cuando lo mostrado es el fallback, no el catalogo real.
        self.openrouter_en_vivo = None

    def get_available_models(self, provider=None, solo_con_tools=False, solo_gratis=False) -> list:
        """Modelos disponibles para el proveedor dado.

        solo_con_tools: si True, filtra los que no declaran la capacidad
        'tools' de Ollama. Solo aplica al proveedor ollama; para los demas
        no hay forma de consultarlo y se devuelve la lista intacta.

        solo_gratis: si True, filtra a los modelos con precio cero segun
        el catalogo de OpenRouter (ver src.models.openrouter._es_gratis).
        Solo aplica al proveedor openrouter; ollama y huggingface no
        tienen precio que consultar y lo ignoran, igual que ignoran
        solo_con_tools.
        """
        current_provider = provider or self.provider

        if current_provider == "ollama":
            modelos = self._get_ollama_models()
            if solo_con_tools:
                from src.models.capacidades import filtrar_por_tools
                modelos = filtrar_por_tools(modelos)
                self.models = modelos
            return modelos
        elif current_provider == "huggingface":
            return self._get_hf_models()
        elif current_provider == "openrouter":
            return self._get_openrouter_models(solo_con_tools, solo_gratis)
        else:
            return []

    def _get_ollama_models(self) -> list:
        if host_activo() is not None:
            # Modo remoto: el binario `ollama` listaria los modelos de ESTA
            # maquina, no los del servidor. Se pregunta al servidor.
            try:
                self.models = [m.model for m in api().list().models]
                return self.models
            except Exception:
                self.models = []
                return []
        try:
            cmd_output = subprocess.check_output(["ollama", "list"], text=True)
            self.models = [
                line.split()[0]
                for line in cmd_output.strip().split("\n")
                if "Available" not in line and "NAME" not in line.upper()
            ]
            return self.models
        except (subprocess.CalledProcessError, FileNotFoundError):
            return []

    def _get_hf_models(self) -> list:
        """Escanea la ruta configurada para encontrar modelos locales."""
        self.models = []
        base_path = cfg.HF_MODELS_PATH
        print(f"Escaneando modelos en Hugging Face local path: {base_path}")

        if not os.path.exists(base_path):
            print(f"Warning: HF_MODELS_PATH does not exist: {base_path}")
            return []

        # Escanear buscando archivos de modelo
        for root, dirs, files in os.walk(base_path):
            for file in files:
                if file.endswith((".safetensors", ".bin", ".gguf")):
                    # Si el archivo está directamente en base_path, usar el nombre del archivo
                    if root == base_path:
                        if file not in self.models:
                            self.models.append(file)
                    else:
                        # Si está en una subcarpeta, usar la ruta relativa
                        relative_path = os.path.relpath(root, base_path)
                        if relative_path not in self.models:
                            self.models.append(relative_path)

        print(f"Modelos encontrados en {base_path}:")
        for model in self.models:
            print(f"  - {model}")

        return self.models

    def _get_openrouter_models(self, solo_con_tools=False, solo_gratis=False) -> list:
        """Catalogo en vivo de OpenRouter (ver src.models.openrouter),
        filtrado por 'tools' y/o 'gratis' si se pide. Si no se pudo
        consultar la API (red caida, timeout, respuesta malformada), cae
        al listado fijo de cfg.OPENROUTER_MODELS -- ver el comentario
        junto a esa lista: ya no es la fuente de verdad, es solo lo que
        se ofrece cuando no hay red. self.openrouter_en_vivo registra
        cual de los dos paso para que la vista pueda avisar en vez de
        presentar el fallback como si fuera el catalogo real.
        """
        from src.models.openrouter import obtener_modelos
        resultado = obtener_modelos(solo_con_tools=solo_con_tools, solo_gratis=solo_gratis)
        self.openrouter_en_vivo = resultado.en_vivo
        if resultado.en_vivo:
            return resultado.modelos
        return cfg.OPENROUTER_MODELS

    def check_available_models(self) -> bool:
        return len(self.models) > 0

    def display_models(self, flag: bool):
        """Muestra los modelos disponibles en un formato claro."""
        if flag:
            if not self.models:
                self.get_available_models()

            if not self.models:
                print(f"No se pudieron encontrar modelos disponibles para {self.provider}.")
                return

            print(f"\n🔍 Modelos de IA disponibles en {self.provider}:")
            print("----------------------------------------")

            for idx, model in enumerate(sorted(self.models), 1):
                print(f"{idx}. {model}")

            print("\nTotal de modelos disponibles:", len(self.models))


if __name__ == "__main__":
    manager = ModelManager()
    
    print("--- Ollama ---")
    ollama_models = manager.get_available_models("ollama")
    manager.display_models(True)
    
    print("\n--- Hugging Face ---")
    hf_models = manager.get_available_models("huggingface")
    manager.display_models(True)

