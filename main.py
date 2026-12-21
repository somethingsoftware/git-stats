#!/usr/bin/env python3
import os
import math
import click
from typing import Any, Callable
from dataclasses import dataclass
import time
import tempfile
import pandas as pd
import seaborn as sns
import matplotlib.pyplot as plt
from adjustText import adjust_text # type: ignore
import re

from github import github
from cloc import cloc

def timed_function(title: str, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    start = time.time()
    ret = func(*args, **kwargs)
    print(f"{title} {time.time() - start} seconds.")
    return ret

# bubble color for languages GitHub has no color for
UNKNOWN_LANG_COLOR = '#cccccc'

def spread_duplicate_points(df: pd.DataFrame, spread: float = 0.06) -> pd.DataFrame:
    """Nudge languages that share the exact same (files, repos) point onto a
    small ring around it so every bubble stays visible. The offset is
    multiplicative so it looks the same size anywhere on the log axes."""
    df = df.copy()
    df['files'] = df['files'].astype(float)
    df['repos'] = df['repos'].astype(float)
    for _, group in df.groupby(['files', 'repos']): # type: ignore
        count = len(group)
        if count < 2:
            continue
        for i, idx in enumerate(group.index):
            angle = 2 * math.pi * i / count
            df.at[idx, 'files'] *= math.exp(spread * math.cos(angle))
            df.at[idx, 'repos'] *= math.exp(spread * math.sin(angle))
    return df

def count_label_overlaps(texts: list[Any], ax: Any) -> int:
    """Count pairs of labels whose boxes overlap on screen."""
    renderer = ax.figure.canvas.get_renderer()
    boxes = [t.get_bbox_patch().get_window_extent(renderer) for t in texts]
    return sum(a.overlaps(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])

def separate_labels(texts: list[Any], ax: Any, x: list[float], y: list[float],
                    max_attempts: int = 5) -> None:
    """Push labels apart with adjustText, rerunning with stronger repulsion
    while any still overlap. The result depends on font metrics and library
    versions, so a single pass isn't always enough. x and y are the data
    points, which labels are also kept off of."""
    force = 0.1
    for _ in range(max_attempts):
        _, arrows = adjust_text(texts, x=x, y=y, ax=ax, expand=(1.3, 1.6), iter_lim=2000,
                                force_text=(force, 2 * force),
                                arrowprops=dict(arrowstyle='-', color='gray', lw=0.5))
        ax.figure.canvas.draw()
        if count_label_overlaps(texts, ax) == 0:
            return
        # the next pass draws its own leader lines
        for arrow in arrows:
            arrow.remove()
        force *= 2

@dataclass
class DowloadConfig:
    tmp_dir: str
    username: str
    exclude: list[str]
    max_repos: int
    exclude_forks: bool
    do_print: bool

# Download the repos
def download_repos(config: DowloadConfig) -> bool:
    try:
        if (github.check_usr_valid(config.username) == False):
            if config.do_print:
                print(f"User {config.username} not found.")
            return False

        repos = github.get_repos(config.username, config.max_repos)
        if (repos == None):
            if config.do_print:
                print(f"Failed to get repo names for {config.username}.")
            return False

        if config.do_print:
            print(f"Found {len(repos)} repos.")
        for repo in repos:
            if repo['clone_url'] in config.exclude:
                continue
            if github.check_fork(repo) and config.exclude_forks:
                continue
            if config.do_print:
                print(f"Cloning {repo.get('name')}...")

            clone_dir = os.path.join(config.tmp_dir, repo['name'])
            code = os.system(f"git clone --depth 1 {repo['clone_url']}  {clone_dir} 2> /dev/null")
            if code:
                print(f"failure trying to clone repo '{repo['name']}'")

    except Exception as e:
        print(e)
        return False
    return True

@click.command()
@click.option('--username', prompt='github username',
	help='The github username for which you want to analyze language use.')
@click.option('--max_repos', default=100, help='The max number of repos to analyze. (default: 100)')
@click.option('--excluded_langs', default='Text', help='Languages to exclude from the analysis. (type: list[str], default: "[\'Text\']")')
@click.option('--excluded_repos', default="", help='Repos to exclude from the analysis. (type: list[str], default: "[]")')
@click.option('-n', is_flag=True, default=True, help='Disable printing of git cloneing statuses.')
@click.option('-e', is_flag=True, default=True, help='Exclude forks from the analysis.')
@click.option('-d', is_flag=True, default=False, help='Don\'t delete temp directory and print it.')
def main(username: str, max_repos: int, excluded_langs: str, excluded_repos: str,
         n: bool, e: bool, d: bool) -> None:
    excluded_languages: list[str] = re.split('[, ]+', excluded_langs)
    excluded_repositories: list[str] = re.split('[, ]+', excluded_repos)
    temp_dir_obj = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    temp_dir = temp_dir_obj.name
    if d:
        print(f"Temp directory: {temp_dir}")

    # start total timer
    total_start = time.time()
    # start a timer
    start = time.time()
    config = DowloadConfig(
        tmp_dir=temp_dir,
        username=username,
        exclude=excluded_repositories,
        max_repos=max_repos,
        exclude_forks=e,
        do_print=n
        )
    ret = download_repos(config)
    if not ret:
        print("Failed to download repos.")
        return
    print(f"Downloaded repos in {time.time() - start} seconds.")


    langs = timed_function("Counted repos in", cloc.count_lang_repos, temp_dir)
    percentages = timed_function("Calculated percentages in", cloc.language_percentage, langs)

    if not d:
        timed_function("Deleted repos in", temp_dir_obj.cleanup)

    languages: dict[str, Any] = dict()
    for language in percentages:
        if language in excluded_languages:
            continue
        languages[language] = {
            'files': langs[language].nFiles,
            'lines': langs[language].code,
            'percentage': percentages[language],
            'repos': langs[language].repos,
            'name': language}

    if not languages:
        print("No languages found.")
        return

    df = pd.DataFrame(languages).transpose() # type: ignore

    # draw the biggest bubbles first so smaller ones stay visible on top
    df = df.sort_values(by="lines", ascending=False) # type: ignore
    df = spread_duplicate_points(df)

    # color each bubble with GitHub's color for that language
    gh_colors = timed_function("Fetched language colors in", github.get_language_colors)
    palette: dict[str, str] | None = None
    if gh_colors:
        palette = {str(lang): github.language_color(str(lang), gh_colors) or UNKNOWN_LANG_COLOR
                   for lang in df.index}
    else:
        print("Couldn't fetch GitHub language colors, using default color.")

    plt.figure(figsize=(12, 8)) # type: ignore
    # use the scatterplot function to build the bubble map
    ax = sns.scatterplot( # type: ignore
        data=df,
        x="files",
        y="repos",
        size="lines",
        hue="name" if palette else None,
        palette=palette,
        legend=False,
        sizes=(20, 2000),
        alpha=0.6,
        edgecolor='black',
        linewidth=0.5)

    plt.xscale('log') # type: ignore
    plt.yscale('log') # type: ignore
    # pad the axes so bubbles on the edges aren't clipped
    ax.margins(0.15)

    texts = []
    for i in range(df.shape[0]):
        frame: pd.Series[Any] = df.iloc[i]
        bbox = dict(facecolor='black', alpha=0.6, boxstyle='round,pad=0.2')
        fontdict = dict(color='white', size=9)
        texts.append(plt.text( # type: ignore
            x=frame.files,
            y=frame.repos,
            s=str(frame.name),
            fontdict=fontdict,
            bbox=bbox))

    # move the labels apart so they don't overlap each other,
    # and draw a line back to the point when a label is moved
    separate_labels(texts, ax, list(df['files']), list(df['repos']))

    print(f"Total time: {time.time() - total_start} seconds.")
    # show the graph
    plt.show() # type: ignore

if __name__ == "__main__":
	main()
