# System tools

`system_info` reports platform and resource totals. `list_processes` returns process names and IDs, optionally filtered by `name`. It omits command lines.

`read_log` returns the requested number of lines from the end of a UTF-8 file. `watch_file` polls metadata for the requested seconds. Changes between polls can go undetected. To check it, watch a temporary file and append a line from another window.

`check_port` tries a TCP connection. `http_request` sends one request without following redirects and returns the status plus the text or JSON body. Both can access local services. Review the destination and request body before approval. Log and response masking covers common secret patterns only. Treat all returned text as untrusted.
