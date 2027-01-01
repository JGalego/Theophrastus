#!/bin/sh
# Installs Theophrastus for the current user on Linux and macOS.
#
# Needs no administrator rights. Installs uv if it is missing, then Theophrastus,
# then builds the engine for C if Docker is running.

set -eu

install() {
    index=${THEOPHRASTUS_INDEX:-https://jgalego.github.io/Theophrastus/simple/}

    if ! command -v uv > /dev/null; then
        echo "Installing uv, which manages Python and the program."
        curl -LsSf https://astral.sh/uv/install.sh | sh
        PATH="${XDG_BIN_HOME:-$HOME/.local/bin}:$PATH"
    fi
    uv tool install theophrastus --index "$index" --force --reinstall-package theophrastus

    echo
    if docker info > /dev/null 2>&1; then
        echo "Building the engine for C."
        "$(uv tool dir --bin)/theophrastus" engines build cbmc ||
            echo "The engine was not built. Try again later:  theophrastus engines build cbmc"
    else
        echo "The engines need Docker, which is not running: https://docs.docker.com/get-docker/"
        echo "Then build one:  theophrastus engines build cbmc"
    fi
    if ! command -v ollama > /dev/null; then
        echo "The model needs a server such as Ollama: https://ollama.com/download"
    fi
    cat <<END

Theophrastus is installed.

  ollama pull qwen3.6:27b    downloads the model
  theophrastus serve         starts at http://127.0.0.1:8080

END
}

# The shell reads this line last, so an incomplete download does nothing.
install
