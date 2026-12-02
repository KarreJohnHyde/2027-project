# Model and experiment records

The 46-entry model catalogue is `model_registry/models.json`; detailed existing cards are under `docs/models/` and `docs/validation/models/`. This expansion did not train, replace, register or clinically activate any model.

Every included experiment must retain task, modality/anatomy, dataset/version/rights, frozen patient split, preprocessing version/parameters, code commit and dirty state, seed, hardware, checkpoint SHA-256, held-out predictions, actual metrics, calibration/abstention status and limitations. The volumetric trainer records these in `execution.json` and checkpoint metadata; native-grid held-out predictions preserve the original affine/header.

The CT preprocessing profile clips documented HU to a fixed window, rescales and records its network-IJK to native-IJK/RAS transform. Categorical predictions are restored by nearest-neighbour interpolation. Surface metrics are available only on eligible native-mm orthogonal grids; empty classes and undeclared units remain undefined. Patient confidence intervals need the documented minimum patient count.

Paired benchmark schemas are in `dataset_registry/paired-benchmark.schema.json`. The supplied example has synthetic checkpoint identifiers and labels solely to test software contracts. It is explicitly not a trained model or performance evidence. Paired reports never mark an input model clinically validated.
