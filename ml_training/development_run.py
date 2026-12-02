"""Fresh local training output and review candidates, without registry publication."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import re
import sys
import time
import shutil
import uuid

import torch

from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, git_revision, sha256_file


class DevelopmentRun:
    def __init__(self, model_id: str, task_id: str, config: dict, output: Path):
        require_training_authorization(model_id, task_id)
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,96}', model_id) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', task_id):
            raise ValueError('SAFE_DEVELOPMENT_IDENTITY_REQUIRED')
        target = self.output_location(output)
        if target.exists(): raise ValueError('NEW_OUTPUT_DIRECTORY_REQUIRED')
        self.model_id, self.task_id, self.directory = model_id, task_id, target
        self.run_id = model_id + '-' + uuid.uuid4().hex[:12] + '-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        self.started = time.monotonic()
        self.directory.mkdir(parents=True, exist_ok=False)
        self.write_json('config.json', {'model_id':model_id,'task_id':task_id,'run_id':self.run_id,
            'config':config,'scope':'DEVELOPMENT_ONLY','clinical_validation':False,'automatic_registry_promotion':False,
            'environment':{'python':sys.version,'platform':platform.platform(),'torch':torch.__version__,
                           'execution_device':config.get('device','cpu')},'git':git_revision()})

    @staticmethod
    def output_location(output: Path) -> Path:
        target = output.resolve()
        artifacts = (ROOT / 'artifacts').resolve()
        if (target == artifacts or not target.is_relative_to(artifacts)
                or target.is_relative_to((ROOT / 'artifacts/training').resolve())):
            raise ValueError('ISOLATED_ARTIFACT_OUTPUT_REQUIRED')
        return target

    @classmethod
    def reopen(cls, model_id: str, task_id: str, config: dict, output: Path) -> 'DevelopmentRun':
        """Continue an interrupted run in its own directory (2026-11-21). Refused unless the directory is this run's,
        its recorded configuration is identical, training has not finished and the protected test split was never
        opened. Earlier files stay as written; only events.jsonl and the resume state grow."""
        require_training_authorization(model_id, task_id)
        target = cls.output_location(output)
        recorded_path = target / 'config.json'
        if not recorded_path.is_file(): raise ValueError('RESUMABLE_RUN_DIRECTORY_REQUIRED')
        recorded = json.loads(recorded_path.read_text(encoding='utf-8'))
        normalized = json.loads(json.dumps(config, default=lambda value: str(value) if isinstance(value, Path) else repr(value)))
        if recorded.get('model_id') != model_id or recorded.get('task_id') != task_id or recorded.get('config') != normalized:
            raise ValueError('RESUME_CONFIGURATION_DIFFERS_FROM_THE_RECORDED_RUN')
        if (target / 'test-started.json').exists():
            raise ValueError("RESUME_REFUSED_TEST_ALREADY_STARTED: a second test pass needs the owner's decision")
        if (target / 'model.pt').exists() or (target / 'candidate.json').exists():
            raise ValueError('RUN_ALREADY_FINISHED_TRAINING')
        run = cls.__new__(cls)
        run.model_id, run.task_id, run.directory, run.run_id = model_id, task_id, target, recorded['run_id']
        run.started = time.monotonic()
        return run

    def child(self, name: str) -> Path:
        path = Path(name)
        if path.is_absolute() or '..' in path.parts or not name or ':' in name:
            raise ValueError('RELATIVE_DEVELOPMENT_CHILD_REQUIRED')
        target = (self.directory / path).resolve()
        if not target.is_relative_to(self.directory): raise ValueError('DEVELOPMENT_PATH_ESCAPE_REFUSED')
        return target

    def write_json(self, name: str, payload) -> Path:
        path = self.child(name)
        with path.open('x',encoding='utf-8') as handle:
            json.dump(payload,handle,indent=2,allow_nan=False,default=lambda value:str(value) if isinstance(value,Path) else repr(value))
            handle.write('\n')
        return path

    def write_text(self, name: str, value: str) -> Path:
        path = self.child(name)
        with path.open('x',encoding='utf-8') as handle: handle.write(value)
        return path

    def copy_file(self, name: str, source: Path) -> Path:
        path = self.child(name)
        before = sha256_file(source)
        with source.open('rb') as source_handle, path.open('xb') as target_handle:
            shutil.copyfileobj(source_handle,target_handle,1024*1024)
        if sha256_file(source) != before or sha256_file(path) != before:
            raise ValueError('SOURCE_CHANGED_DURING_DEVELOPMENT_COPY')
        return path

    def save_checkpoint(self, payload: dict):
        path = self.child('model.pt')
        with path.open('xb') as handle: torch.save(payload,handle)
        return path,sha256_file(path)

    def log(self, **values):
        record = {'seconds':round(self.elapsed_seconds,2),**values}
        print(json.dumps(record),flush=True)
        with self.child('events.jsonl').open('a',encoding='utf-8') as handle: handle.write(json.dumps(record)+'\n')

    @property
    def elapsed_seconds(self): return time.monotonic()-self.started

    def candidate(self, sources: dict[str,Path]):
        from ml_training.candidate_bundle import ROLES
        if set(sources) != ROLES: raise ValueError('EXACT_DEVELOPMENT_CANDIDATE_ROLES_REQUIRED')
        artifacts = {}
        for role,path in sources.items():
            path = path.resolve()
            if not path.is_relative_to(self.directory) or not path.is_file(): raise ValueError('LOCAL_DEVELOPMENT_ROLE_FILE_REQUIRED')
            artifacts[role] = {'path':path.relative_to(self.directory).as_posix(),'sha256':sha256_file(path),'bytes':path.stat().st_size}
        return self.write_json('candidate.json',{'schema_version':'medtwin.development-candidate.v1',
            'model_id':self.model_id,'task_id':self.task_id,'run_id':self.run_id,'artifacts':artifacts,
            'state':'UNPROMOTED_DEVELOPMENT_CANDIDATE','clinical_activation':False,'publication_authorized':False,
            'independent_review_performed':False,'automatic_registry_promotion':False})
