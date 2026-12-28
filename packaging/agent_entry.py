"""PyInstaller entry point. The package uses relative imports, so freeze this shim
instead of src/pumpomatic/agent/__main__.py."""

from pumpomatic.agent.__main__ import main

main()
