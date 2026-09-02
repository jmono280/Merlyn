#!/bin/bash

# 1. Forzar versión 3.12.0 con pyenv
echo "Configurando Python 3.12.0..."
pyenv install 3.12.0 -s  # El flag -s salta la instalación si ya existe
pyenv local 3.12.0

# 2. Crear entorno virtual si no existe
if [ ! -d ".venv" ]; then
    echo "Creando entorno virtual .venv..."
    python -m venv .venv
fi

# 3. Activar y actualizar
echo "Activando entorno e instalando dependencias..."
source .venv/bin/activate

# 4. Instalar LangChain y Pydantic (esto evita el error que tenías)
pip install --upgrade pip
pip install langchain langchain-openai pydantic

echo "---"
echo "✅ Todo listo. Para empezar a trabajar ejecuta:"
echo "source .venv/bin/activate"