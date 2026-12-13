from pathlib import Path

from scripts.compare_ensemble_trials import main


if __name__ == "__main__":
    main(Path(__file__).with_name("01_dynamic_model_selection.pt"))
