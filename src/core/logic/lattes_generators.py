from typing import Dict, List


class LattesListGenerator:
    """
    Generates the list file (``lattes.list``) with the researchers' Lattes IDs.
    """

    def generate_from_db(self, list_path: str, researchers: List[Dict]) -> None:
        """
        Generates the list file from a list of researcher dictionaries.

        Args:
            list_path: Absolute path where the .list file will be saved.
            researchers: List of dicts, each must have 'name' and 'lattes_id'.
        """
        lines = []
        for r in researchers:
            lattes_id = r.get("lattes_id")
            name = r.get("name")
            if lattes_id and name:
                lines.append(f"{lattes_id},{name}")

        with open(list_path, "w") as f:
            f.write("\n".join(lines))
