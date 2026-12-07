from rich.console import Console
from datetime import datetime


def log(agent: str, message: str):

    timestamp = datetime.now().strftime(
        "%H:%M:%S"
    )

    print(
        f"[{timestamp}] [{agent}] {message}"
    )



console = Console()


def log(
    agent,
    message
):

    console.print(
        f"[bold green]{agent}[/] "
        f"{message}"
    )