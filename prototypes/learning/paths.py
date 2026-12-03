"""Resolve learning preview inputs and publish paths from a checkout root."""

from dataclasses import dataclass
from pathlib import Path


DEFAULT_PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class LearningPaths:
    project_root: Path
    output_dir: Path | None = None
    libras_bundle: Path | None = None
    libras_python: Path | None = None
    libras_slrt_bundle: Path | None = None

    def __post_init__(self):
        object.__setattr__(self, 'project_root', Path(self.project_root).resolve())
        for name, default in (
            ('output_dir', 'artifacts/learning-preview'),
            ('libras_bundle', 'libras-course/模型与代码/model'),
            ('libras_python', 'models/macos-inference-20261202/libras-env/bin/python'),
            ('libras_slrt_bundle', 'artifacts/experiments/libras-slrt44-drive-20261203/source'),
        ):
            value = getattr(self, name)
            # Preserve symlinked virtualenv interpreters so Python detects its environment.
            object.__setattr__(self, name, self.project_root / (default if value is None else Path(value)))

    @property
    def frontend_dir(self):
        return self.project_root / 'prototypes/learning/frontend'

    @property
    def chapter_html(self):
        return self.project_root / 'prototypes/learning/sources/csl-eight-chapters/SignBridge_Journey_8Chapters.html'

    @property
    def csl_display_repairs(self):
        return self.project_root / 'prototypes/learning/sources/csl-display-repairs.json'

    @property
    def csl_complete_takes_dir(self):
        return self.csl_display_repairs.parent / 'csl-complete-takes'

    @property
    def csl_left_visibility(self):
        return self.csl_display_repairs.with_name('csl-left-visibility.json')

    @property
    def libras_course_dir(self):
        return self.project_root / 'libras-course'

    @property
    def libras_archive(self):
        return self.libras_course_dir / 'Libras_训练视频_216段.zip'

    @property
    def libras_course_metadata(self):
        override = self.libras_course_dir / 'build_data.local.json'
        if self.libras_archive.is_file() and override.is_file():
            return override
        return self.libras_course_dir / 'build_data.json'

    @property
    def motion_archive(self):
        return self.project_root / 'assets/action_archive/signbridge-chrome-extension-motion-demo-20261022.zip'

    @property
    def presentation_dir(self):
        return self.project_root / 'artifacts/linux-runtime/presentation-v14a'

    @property
    def animation_web_dir(self):
        return self.project_root / 'slbridge/web/animation'

    @property
    def communication_web_dir(self):
        return self.project_root / 'slbridge/web/communication'

    @property
    def word_library_dir(self):
        return self.project_root / 'external/SignSparK_Retrieval/word-library-v1'

    @property
    def csl_live_manifest(self):
        return self.project_root / 'configs/learning-demo/slrt/manifest.json'

    @property
    def mediapipe_dir(self):
        return self.project_root / 'docs/product-prototype/vendor/mediapipe'
