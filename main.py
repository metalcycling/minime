# %% Modules

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

# %% API instantiation

app = FastAPI()

# %% Routes

@app.get("/", response_class=PlainTextResponse)
def hello() -> str:
    return "hello-world"

# %% End of file
