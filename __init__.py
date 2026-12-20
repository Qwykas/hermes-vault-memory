"""Compatibility entrypoint for an installed fork of the upstream plugin."""
if __package__:
    from .plugin import register
else:
    from plugin import register
