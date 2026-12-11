# Wheel costruite localmente

PyPI pubblica alcune dipendenze solo come sorgente (sdist). Il pacchetto Windows installa solo wheel
(`--only-binary=:all:`, impronte nel lock), quindi qui c'e' la wheel costruita una volta dal sorgente ufficiale.
`costruisci_pacchetto.py` la trova con `--find-links`; l'impronta e' fissata in `requisiti-win64.lock`.

| wheel | origine | licenza |
| --- | --- | --- |
| `proxy_tools-0.1.0-py3-none-any.whl` | sdist PyPI `proxy_tools-0.1.0.tar.gz`, SHA-256 `ccb3751f529c047e2d8a58440d86b205303cf0fe8146f784d1cbcd94f0a28010`; costruita con `pip wheel --no-deps` il 2026-12-11; `proxy_tools/__init__.py` identico al sorgente | MIT secondo i metadati; il file dichiara codice tratto da Werkzeug (BSD) |

Dipendenza di pywebview (finestra del programma). Il sorgente non contiene un file di licenza: prima della vendita
va incluso il testo delle licenze di terze parti (vedi `docs/INSTALLAZIONE_WINDOWS.md`, finestra del programma).
