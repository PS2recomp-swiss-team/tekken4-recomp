"""Display lobby keys sent by T4. The game owns character and stage selection."""
RANDOM = "random"


class Names:
    @staticmethod
    def fighter_name(key):
        return str(key or "").replace("_", " ").title()

    @staticmethod
    def fighter_display_code(key):
        return str(key or "")[:3].upper()


def table():
    return Names()
