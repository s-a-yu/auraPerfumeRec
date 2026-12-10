"""Download the embedding model at build time (used by render.yaml)."""

from app.embeddings import MODEL_NAME, embed_query

if __name__ == "__main__":
    vector = embed_query("test")
    print(f"{MODEL_NAME} ready, dim={vector.shape[0]}")
