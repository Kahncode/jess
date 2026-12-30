"""
Searching and reading the web (tech §5.4), for the researcher alone (`jess.agents.researcher`).

- `addresses`: which addresses may be opened: only those the run was given, and never one outside the network's rules.
- `engines`: Jess's own search, behind one function: the only place that names a search engine.
- `searching`: whoever searches, as you chose, and how long an engine that refused is left alone.
- `reading`: a page fetched and turned into text in the sandbox, its redirects followed one address at a time.
- `route`: whether a page or a search goes out from your home or from the server, and `home`: the test of that route.
- `outing`: one program in the sandbox, which reaches the hosts named for it and nothing else.
- `in_sandbox`: those programs. They run there alone, and nothing of Jess is in their reach.
"""
