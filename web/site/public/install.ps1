# Installs Theophrastus for the current user on Windows.
#
# Needs no administrator rights. Installs uv if it is missing, then Theophrastus,
# then builds the engine for C if Docker is running.

function Install-Theophrastus {
    # Programs also write to the error stream when nothing is wrong. Their exit codes decide.
    $ErrorActionPreference = "Continue"
    $index = $env:THEOPHRASTUS_INDEX
    if (-not $index) { $index = "https://jgalego.github.io/Theophrastus/simple/" }

    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Write-Host "Installing uv, which manages Python and the program."
        Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
        $env:Path = "$HOME\.local\bin;$env:Path"
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
            throw "uv was installed but cannot be found. Open a new terminal and run this again."
        }
    }
    uv tool install theophrastus --index $index --force --reinstall-package theophrastus
    if ($LASTEXITCODE) { throw "uv could not install Theophrastus." }

    Write-Host ""
    $docker = Get-Command docker -ErrorAction SilentlyContinue
    if ($docker -and (docker info --format "{{.OSType}}" 2>$null) -eq "linux") {
        Write-Host "Building the engine for C."
        & "$(uv tool dir --bin)\theophrastus" engines build cbmc
        if ($LASTEXITCODE) {
            Write-Host "The engine was not built. Try again later:  theophrastus engines build cbmc"
            $global:LASTEXITCODE = 0
        }
    } else {
        Write-Host "The engines need Docker with Linux containers, which is not running: https://docs.docker.com/get-docker/"
        Write-Host "Then build one:  theophrastus engines build cbmc"
        # The installation has not failed, so its exit code must not say so.
        $global:LASTEXITCODE = 0
    }
    if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
        Write-Host "The model needs a server such as Ollama: https://ollama.com/download"
    }
    Write-Host @"

Theophrastus is installed.

  ollama pull qwen3.6:27b    downloads the model
  theophrastus serve         starts at http://127.0.0.1:8080

"@
}

Install-Theophrastus
