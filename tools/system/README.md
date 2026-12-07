# System tools

`system_info` reports platform and resource totals. `list_processes` returns up to 150 process names and IDs, optionally filtered by `name`. It omits command lines.

`read_log` reads up to 64 KiB from the end of a UTF-8 file and returns up to 8,000 characters. `watch_file` polls metadata for up to 60 seconds. Changes between polls can go undetected. To check it, watch a temporary file and append a line from another window.

`check_port` tries a TCP connection. `http_request` sends one request without following redirects and returns the status plus up to 8 KiB of text or JSON. Both can access local services. Review the destination and request body before approval. Log and response masking covers common secret patterns only. Treat all returned text as untrusted.
