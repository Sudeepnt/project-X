"""Every function of the toolbox. Importing this registers them; heavy libraries are imported only inside the
function that needs them, so starting a process to run one stays quick."""

from projectx.spine.toolbox.tools import (  # noqa: F401
    archives,
    codes,
    documents,
    media,
    numbers,
    pdf,
    pictures,
    tables,
    text,
)
