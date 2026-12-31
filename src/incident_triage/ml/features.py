"""Text clean-up, in its own module so a saved model can be loaded by any program."""
import re


def normalise(text):
    """Hide table names, pipeline names and numbers, which say nothing about the category."""
    text = re.sub(r"\b\w+[_-]\w+\b", " ident ", text.lower())
    return re.sub(r"\d+", " num ", text)
