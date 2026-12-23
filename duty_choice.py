def validate_choice(model, thinking, line):
    if not all(type(v) is str for v in (model, thinking, line)):
        raise ValueError("Invalid choice")
    if (model, thinking, line) not in {
        ("gpt", "default", "office"),
        ("gpt", "default", "codexapi"),
        ("ds", "normal", "official"),
        ("ds", "max", "official"),
        ("qwen", "default", "local"),
        ("none", "off", "local"),
    }:
        raise ValueError("Invalid choice")
