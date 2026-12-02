def format_amount(value):
    return f'-{value}' if value < 0 else str(value)
