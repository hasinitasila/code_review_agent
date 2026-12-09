import subprocess


def echo_message(message):
    completed = subprocess.run(
        ["echo", str(message)],
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()
