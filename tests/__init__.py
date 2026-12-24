"""Nessuna prova chiede a GitHub le versioni del launcher."""
import release

release._get = lambda url: b"[]"
