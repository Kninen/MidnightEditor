"""Sample Python file for syntax highlight testing."""

import json
from pathlib import Path


def greet(name: str) -> str:
    """Return a greeting message."""
    return f"Hello, {name}!"


class Greeter:
    """A simple greeter class."""

    @staticmethod
    def version() -> str:
        return "1.0"

    def __init__(self, prefix: str = "Hi"):
        self.prefix = prefix

    def say(self, who: str) -> None:
        print(f"{self.prefix}, {who}!")


def main() -> None:
    # Loop and conditionals
    for i in range(3):
        if i % 2 == 0:
            print(greet("World"))
        else:
            g = Greeter()
            g.say("Python")

    # Numbers and literals
    count = 42
    pi = 3.14159
    flag = True
    nothing = None


if __name__ == "__main__":
    main()
