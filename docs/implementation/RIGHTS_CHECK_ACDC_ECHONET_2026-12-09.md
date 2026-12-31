# Rights check for ACDC and EchoNet · 9 December 2026

The owner asked for the ACDC and EchoNet licence checks before `acdc-cardiac-gpu-v9` and `echonet-ood-recal-v9` run
(project chat, 06:01 UTC). Both datasets already carry a recorded owner authorization in `dataset_registry/tasks.json`;
this check re-read the publishers' current pages.

| Dataset | Publisher's terms today | Existing authorization | Outcome |
| --- | --- | --- | --- |
| ACDC (`acdc-cardiac-mri`) | The CREATIS site says the data and ground truth remain publicly available and that the Bernard et al. 2018 IEEE TMI paper must be cited for any use. No licence text is published on the site or on the IEEE DataPort mirror (DOI 10.21227/15nq-n547, licence field blank). Data were anonymized under the Dijon hospital ethics committee. | Owner, 25 Oct 2026: local, non-commercial research training and evaluation; no redistribution of images or masks. | **Permitted for this protocol** as local non-commercial research with the citation. Because no licence is published, no image, mask or checkpoint trained on ACDC is published, redistributed or used commercially; that needs written terms from the organisers, through the contact address on the CREATIS ACDC page. |
| EchoNet-Dynamic (`echonet-dynamic`) | Stanford AIMI Research Use Agreement: personal, non-commercial research use only; no commercial use or sale; no passing on the download link; each user registers; research use only, not clinical. AIMI asks for acknowledgement in publications. | Owner, 6 Nov 2026: holds the agreement; personal, non-commercial research training and evaluation; no redistribution of videos. | **Permitted for this protocol** as the owner's own non-commercial research. Videos, derived frames and checkpoints stay local and are never published. Publications acknowledge Stanford AIMI and cite Ouyang et al. 2020. |

Both protocols can therefore proceed under their pre-run receipts. Neither dataset nor any derived checkpoint enters the
public snapshot.

Sources (read 9 December 2026):
[CREATIS ACDC databases](https://www.creatis.insa-lyon.fr/Challenge/acdc/databases.html),
[IEEE DataPort ACDC](https://ieee-dataport.org/documents/automatic-cardiac-diagnosis-challenge),
[EchoNet-Dynamic](https://echonet.github.io/dynamic),
[Stanford AIMI EchoNet-Dynamic](https://aimi.stanford.edu/datasets/echonet-dynamic-cardiac-ultrasound),
[Stanford AIMI shared datasets](https://aimi.stanford.edu/shared-datasets).
