"""Launch the local review center and the original dashboard on one origin."""
from backend.web.server import Dashboard, PORT, ThreadingHTTPServer, main

if __name__ == "__main__":
    main()
