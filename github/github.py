import requests
import yaml
from typing import Any

# Check if the user is valid
def check_usr_valid(username: str) -> bool | None:
    api_url = f"https://api.github.com/users/{username}"
    response = requests.get(api_url)
    if (response.status_code == 200):
        return True
    elif (response.status_code == 404):
        return False
    return None

# Get the user's repos
def get_repos(username: str, max_repos: int) -> list[dict[str, Any]] | None:
    api_url = f"https://api.github.com/users/{username}"
    repsonse = requests.get(f"{api_url}/repos?per_page={max_repos}")
    if (repsonse.status_code == 200):
        return repsonse.json()
    return None

# Check if repo is a fork
def check_fork(repo: dict[str, Any]) -> bool:
    if (repo.get('fork') == True):
        return True
    return False


LINGUIST_LANGUAGES_URL = "https://raw.githubusercontent.com/github-linguist/linguist/main/lib/linguist/languages.yml"

# cloc language names that don't match a linguist name or alias
CLOC_TO_LINGUIST: dict[str, str] = {
    'bourne shell': 'Shell',
    'bourne again shell': 'Shell',
    'c shell': 'Shell',
    'korn shell': 'Shell',
    'zsh': 'Shell',
    'c/c++ header': 'C',
    'arduino sketch': 'C++',
    'dos batch': 'Batchfile',
    'vuejs component': 'Vue',
    'objective-c++': 'Objective-C++',
    'visual basic': 'Visual Basic .NET',
    'jsx': 'JavaScript',
}

# Get GitHub's language colors from linguist, keyed by lowercased name and alias
def get_language_colors() -> dict[str, str]:
    try:
        response = requests.get(LINGUIST_LANGUAGES_URL, timeout=10)
        if response.status_code != 200:
            return {}
        languages: dict[str, dict[str, Any]] = yaml.safe_load(response.text)
    except (requests.RequestException, yaml.YAMLError):
        return {}

    colors: dict[str, str] = {}
    for name, info in languages.items():
        color = info.get('color')
        if not color:
            continue
        colors[name.lower()] = color
        for alias in info.get('aliases', []):
            colors.setdefault(alias.lower(), color)
    return colors

# Look up the color for a cloc language name
def language_color(language: str, colors: dict[str, str]) -> str | None:
    key = language.lower()
    if key in colors:
        return colors[key]
    mapped = CLOC_TO_LINGUIST.get(key)
    if mapped is not None:
        return colors.get(mapped.lower())
    return None
