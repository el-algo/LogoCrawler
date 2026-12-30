# Overview

A technical interview project for data engineers.

The objective is to write a python program that will collect as many logos as you can across across a sample of websites.


# Objectives

* Write a program that will crawl a list of website and output their logo URLs.
* The program should read domain names on `STDIN` and write a CSV of domain and logo URL to `STDOUT`.
* A `websites.csv` list is included as a sample to crawl.
* You can't always get it right, but try to keep precision and recall as high as you can. Be prepared to explain ways you can improve. Bonus points if you can measure.
* Be prepared to discuss the bottlenecks as you scale up to millions of websites. You don't need to implement all the optimizations, but be able to talk about the next steps to scale it for production.
* Favicons aren't an adequate substitute for a logo, but if you choose, it's also valuable to extract as an additional field.
* Spare your time on implementing features that would be time consuming, but make a note of them so we can discuss the ideas.
* Please implement using python.
* Please keep 3rd party dependencies to a minimum, unless you feel there's an essential reason to add a dependency.
* We use [Nix](https://nixos.org/nix/) for package management. If you add your dependencies to `default.nix`, then it's easy for us to run your code. Install nix and launch the environment with `nix-shell` (works on Linux, macOS, and most unixes).

Feel free to complete as much or as little of the project as you'd like. Spare your time from implementing features that would be time consuming or uninteresting, and focus instead on parts that would make for better discussion when reviewing together. Make notes of ideas, bugs, and deficiencies to discuss together.

Please don't use AI tools to generate code, docs, or other content for this project. If you do, please limit it to certain files and disclose which files were generated so we don't spend time reviewing them. We're not against using AI tools in our work at MixRank, but it defeats the point of this interview assignment. You'll give a better impression if you write a small and incomplete program by hand than if you submit an awesome program that has traces of LLM output mixed throughout, especially if it is undisclosed.

There's no time limit. Spend as much or as little time on it as you'd like. Clone this git repository (don't fork), and push to a new repository when you're ready to share. We'll schedule a follow-up call to review.

# Results
The logo crawler created for this interview has found 609 of 693 logos from the websites listed on the websites.csv file (609/1000). The pages loaded, but no logo found were 8.4% and non-loading pages 30.7%. From a random sample of 50 websites that reported a logo, 44 of them were right, giving a precision of 88% (in a range of 76-94%) with 95% of confidence. 

13 test runs were executed with a varying number of concurrent fetchs to websites, in order to determine the ideal value for concurrency. The results from 1 to 100 are basically the same, with the balance of logos found and time being 50.

| Concurrency | Logos found | Time (s) |
|------------:|------------:|---------:|
| 1           | 607         | 2034.7   |
| 10          | 609         | 219.2    |
| 50          | 609         | 83.5     |
| 100         | 607         | 81.8     |
| 1000        | 120         | 49.1     |

Connections timeouts rise from 35 at 50 to 803 at 100, with the most likely cause being the test machine/network being satured. The graph below illustrates logos vs concurrency value.

![Concurrency graph for logos.py with websites.csv](results/concurrency.png)

Of the 307 failures at concurrency 50, 53% od them returned HTTP 403, a probable sign of bot blocking, making access a higher limiting factor than logo detection.

## How to run

```sh
# Enter the environment
nix-shell

# Crawl the websites and save the logos as a CSV file (-m prints metrics to STDERR)
python py/logocrawler/logos.py -m websites.csv > out.csv

# Read from STDIN and include a favicon column
cat websites.csv | python py/logocrawler/logos.py -f -m > out.csv

# Repeat the concurrency test (about 50 minutes) and draw the graph
python graph/graph_concurrency.py websites.csv --csv results/concurrency.csv --png results/concurrency.png

# Redraw the graph from the saved results, without crawling
python graph/graph_concurrency.py --plot-only --csv results/concurrency.csv --png results/concurrency.png
```
