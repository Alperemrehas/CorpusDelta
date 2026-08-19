import os

from corpusdelta.core.config import get_settings


def main() -> None:
    settings = get_settings()
    os.environ["HF_HOME"] = settings.hf_home
    token = os.environ.get("HF_TOKEN")
    from transformers import AutoTokenizer

    try:
        AutoTokenizer.from_pretrained(
            settings.chunk_tokenizer_model,
            token=token,
        )
    except OSError as error:
        raise SystemExit(
            "Tokenizer cache preparation failed. Confirm that access to the configured "
            "Hugging Face model has been accepted and that HF_TOKEN is valid."
        ) from error
    print(f"Tokenizer cache prepared for {settings.chunk_tokenizer_model}")


if __name__ == "__main__":
    main()
