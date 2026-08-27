# Stenopad Web — the browser port. `make help` lists everything.
.DEFAULT_GOAL := help
SHELL := /bin/bash

WEB      := web
HELPER   := native/stenopad-audio
HELPER_BIN := native/stenopad-audio-aarch64-apple-darwin

.PHONY: help install install-ml web dev build helper verify test test-all fmt clean

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

install:  ## Sync Python and JS dependencies (no ML — the app boots but cannot transcribe)
	uv sync
	cd $(WEB) && pnpm install

install-ml:  ## Add the ML stack: whisper, parakeet, pyannote, gliner (~5 GB of wheels)
	uv sync --extra ml

build:  ## Build the SPA into web/dist (required before `make web`)
	cd $(WEB) && pnpm run build

web: build  ## Build the SPA and open the app in the browser
	uv run stenopad-web

dev:  ## Vite dev server with HMR; run `uv run stenopad-web --no-browser` alongside
	cd $(WEB) && pnpm run dev

helper:  ## Rebuild the Swift capture helper from source
	cd $(HELPER) && swift build -c release
	cp $(HELPER)/.build/release/StenopadAudioCapture $(HELPER_BIN)
	@echo "installed → $(HELPER_BIN)"

fmt:  ## Format Python
	uv run black src tests
	uv run ruff check --fix src tests

verify:  ## Lint + typecheck both sides
	uv run ruff check .
	uv run black --check .
	uv run mypy src
	cd $(WEB) && pnpm exec tsc --noEmit

test:  ## Fast tests: pytest unit+integration and vitest
	uv run pytest tests/unit tests/integration -q
	cd $(WEB) && pnpm test

test-all: verify  ## Everything the CI gate runs
	./scripts/autocheck.sh

clean:  ## Remove build output
	rm -rf $(WEB)/dist build .ruff_cache .pytest_cache

LLAMA_CPP_BIN ?= $(HOME)/.unsloth/llama.cpp/build/bin

llama: ## Vendor llama-server + its dylibs into native/ (override LLAMA_CPP_BIN)
	@test -x "$(LLAMA_CPP_BIN)/llama-server" || \
		(echo "No llama-server at $(LLAMA_CPP_BIN). Build llama.cpp or set LLAMA_CPP_BIN." && exit 1)
	rm -rf native/llama.cpp && mkdir -p native/llama.cpp
	cp -R "$(LLAMA_CPP_BIN)/." native/llama.cpp/

app: ## Build Stenopad.app (one-dir PyInstaller bundle; needs `make install-ml` first)
	pnpm --dir web build
	uv run pyinstaller --noconfirm --distpath dist --workpath build packaging/stenopad.spec
