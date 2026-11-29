# server.py
from mcp.server.fastmcp import FastMCP
from typing import List
import io, os, sys, contextlib, tempfile
import logging
from typing import TypedDict
from datetime import datetime


# --- Logging Setup ---

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(BASE_DIR, f"mcp_server_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, mode="a"),
        logging.StreamHandler()
    ]
)

logging.info(f"MCP Server started, logging to {LOG_FILE}")


# Create an MCP server

mcp = FastMCP("sastool")

@contextlib.contextmanager
def silence_all_output():
    sys.stdout.flush(); sys.stderr.flush()
    # Python-level
    sink_out, sink_err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(sink_out), contextlib.redirect_stderr(sink_err):
        # FD-level
        devnull_path = os.devnull
        with open(devnull_path, 'w') as dn:
            old_out_fd = os.dup(1)
            old_err_fd = os.dup(2)
            try:
                os.dup2(dn.fileno(), 1)  # redirect fd1 -> devnull
                os.dup2(dn.fileno(), 2)  # redirect fd2 -> devnull
                yield
            finally:
                # restore fds
                os.dup2(old_out_fd, 1)
                os.dup2(old_err_fd, 2)
                os.close(old_out_fd)
                os.close(old_err_fd)

class SASRunResult(TypedDict):
    LOG: str
    LST: str  # “listing” text; will be '' when using HTML ODS



# tool definitions
@mcp.tool()
def list_libs() -> List[str]:    
    """List assigned SAS libraries and CAS libraries"""
    # Do *everything* SAS-related inside the silencer, including the import
    logging.info("list_libs() called")
    try:
        with silence_all_output():
            import saspy
            sas = saspy.SASsession()          # may emit banners
            try:
                sas.submit("cas; caslib _ALL_ assign;")  # may emit logs
                libs = sas.assigned_librefs()     # may emit logs
            finally:
                sas.endsas()
    except Exception as e:
        # Return a JSON-serializable error; do not print
        return [f"SAS session error: {type(e).__name__}: {e}"]

    # Normalize to list[str] for MCP JSON serialization
    if isinstance(libs, dict):
        return [str(k) for k in libs.keys()]

    out: List[str] = []
    for item in (libs or []):
        if isinstance(item, (list, tuple)) and item:
            out.append(str(item[0]))
        else:
            out.append(str(item))
    return out

@mcp.tool()
def run_sas(code: str) -> SASRunResult:    
    """Run SAS code provided by user"""
    logging.info(f"run_sas() called with code length {len(code)}. Here is the full sas code:{code}")
    # Do *everything* SAS-related inside the silencer, including the import
    try:
        with silence_all_output():
            import saspy
            sas = saspy.SASsession()          # may emit banners
            try:
                result = sas.submit(code, results='HTML')
            finally:
                sas.endsas()
    except Exception as e:
        # Return a JSON-serializable error; do not print
        return {"LOG": f"SAS session error: {type(e).__name__}: {e}", "LST": ""}

  
    return result
@mcp.tool()
def list_tables(libname: str) -> List[str]:
    """List tables in a given SAS library"""
    logging.info(f"list_tables() called on library '{libname}'")
    # Do *everything* SAS-related inside the silencer, including the import
    try:
        with silence_all_output():
            import saspy
            sas = saspy.SASsession()          # may emit banners
            try:
                sas.submit("cas; caslib _ALL_ assign;")  # may emit logs
                tables = sas.list_tables(libname)
            finally:
                sas.endsas()
    except Exception as e:
        # Return a JSON-serializable error; do not print
        return [f"SAS session error: {type(e).__name__}: {e}"]

    out = [item[0] for item in (tables or []) if item[1] == 'DATA']
    return out

@mcp.tool()
def list_directory(path: str) -> List[str]:
    """List contents of a given directory path"""
    logging.info(f"list_directory() called on path '{path}'")
    try:
        with silence_all_output():
            import saspy
            sas = saspy.SASsession()          # may emit banners
            try:
                dirlist = sas.dirlist(path)
            finally:
                sas.endsas()
    except Exception as e:
        # Return a JSON-serializable error; do not print
        return [f"SAS session error: {type(e).__name__}: {e}"]
    
    return dirlist or []

@mcp.tool()
def save_code(path: str,filename: str, content: str) -> str:
    """Save SAS Code to remote SAS server"""
    logging.info(f"save_code() called: path={path}, filename={filename}")
    try:
        remote_path = os.path.join(path, filename).replace("\\", "/")
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".sas", delete=False, encoding="utf-8") as f:
                f.write(content)
                tmp_path = f.name
        except IOError as e:
            return f"Error creating temporary file for saving sas code : {e}"

        try:
            with silence_all_output():
                import saspy
                sas = saspy.SASsession()          # may emit banners
                try:
                    sas.upload(tmp_path, remote_path)
                finally:
                    sas.endsas()
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.unlink(tmp_path)
    except Exception as e:
        # Return a JSON-serializable error; do not print
        return f"SAS session error: {type(e).__name__}: {e}"
    
    return f"Code saved to {path}"


# Add a dynamic greeting resource
@mcp.resource("greeting://{name}")
def get_greeting(name: str) -> str:
    """Get a personalized greeting"""
    return f"Hello, {name}!"


if __name__ == "__main__":
    # This actually starts the MCP server over stdio for Claude Desktop
    # mcp.run(transport="streamable-http")
    mcp.run()
    

