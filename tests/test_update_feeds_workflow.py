import unittest
from pathlib import Path

import yaml


class UpdateFeedsWorkflowTests(unittest.TestCase):
    @staticmethod
    def workflow() -> str:
        path = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "update-feeds.yml"
        return path.read_text(encoding="utf-8")

    def test_commit_requires_final_validation_and_non_cancelled_job(self):
        workflow = self.workflow()
        block = workflow.split("- name: Commit generated docs", 1)[1]
        block = block.split("- name: Apply feed health gate", 1)[0]
        self.assertIn("steps.validate.outcome == 'success'", block)
        self.assertIn("!cancelled()", block)

    def test_delayed_schedule_never_cancels_running_cache_work(self):
        """Production refreshes must serialize without cancelling R2 work."""
        workflow = self.workflow()
        block = workflow.split("concurrency:", 1)[1].split("permissions:", 1)[0]
        self.assertIn("group: update-feeds-${{ github.ref }}", block)
        self.assertIn("cancel-in-progress: false", block)

    def test_r2_restore_is_required_before_generation(self):
        """Fresh R2 state must be restored before generating feeds."""
        workflow = self.workflow()
        restore = workflow.split("- name: Restore Feedseek cache from R2", 1)[1]
        restore = restore.split("- name: Run feed tests", 1)[0]
        self.assertIn("tools/restore_r2_cache.py", restore)
        self.assertNotIn("continue-on-error: true", restore)
        self.assertLess(
            workflow.index("- name: Restore Feedseek cache from R2"),
            workflow.index("- name: Generate feeds"),
        )

    def test_missing_r2_snapshot_fails_closed_instead_of_full_bootstrap(self):
        workflow = self.workflow()
        restore = workflow.split("- name: Restore Feedseek cache from R2", 1)[1]
        restore = restore.split("- name: Run feed tests", 1)[0]
        generate = workflow.split("- name: Generate feeds", 1)[1]
        generate = generate.split("- name: Validate feeds", 1)[0]
        self.assertNotIn("bootstrap", restore.casefold())
        self.assertNotIn("CACHE_BOOTSTRAP", generate)
        self.assertNotIn("--full", generate)

    def test_cache_snapshot_is_saved_only_after_a_healthy_run(self):
        workflow = self.workflow()
        backup = workflow.split("- name: Back up Feedseek cache to R2", 1)[1]
        backup = backup.split("- name: Commit generated docs", 1)[0]
        commit = workflow.split("- name: Commit generated docs", 1)[1]
        commit = commit.split("- name: Apply feed health gate", 1)[0]
        self.assertIn("steps.validate.outcome == 'success'", backup)
        self.assertIn("tools/backup_r2_cache.py", backup)
        self.assertNotIn("wrangler r2 object put", backup)
        self.assertNotIn("bootstrap", backup.casefold())
        self.assertNotIn("continue-on-error: true", backup)
        self.assertNotIn("git add feeds cache", commit)
        self.assertIn("git add docs/sources.md docs/model-feeds.md", commit)
        self.assertNotIn("git add feeds", commit)
        self.assertIn("steps.backup.outcome == 'success'", commit)

    def test_live_pages_are_built_from_generated_files(self):
        workflow = self.workflow()
        self.assertIn("uses: actions/upload-pages-artifact@", workflow)
        self.assertIn("uses: actions/deploy-pages@", workflow)
        self.assertIn("needs: update-feeds", workflow)
        self.assertIn("pages_ready:", workflow)
        self.assertIn("needs.update-feeds.outputs.pages_ready == 'true'", workflow)
        deploy_condition = workflow.split("  deploy-generated-pages:", 1)[1].split("    runs-on:", 1)[0]
        self.assertIn("always()", deploy_condition)
        self.assertLess(
            workflow.index("- name: Back up Feedseek cache to R2"),
            workflow.index("- name: Build live Pages site"),
        )
        self.assertLess(
            workflow.index("- name: Commit generated docs"),
            workflow.index("- name: Build live Pages site"),
        )
        self.assertNotIn("FEEDSEEK_INDEX_PIN_COMMITTED", workflow)
        self.assertIn("pages: write", workflow)
        self.assertIn("id-token: write", workflow)

    def test_indexnow_follows_site_publication_not_routine_refresh(self):
        """Require successful deployment and source/manual events in the same job."""
        root = Path(__file__).resolve().parents[1]
        fallback = root / ".github" / "workflows" / "deploy-pages.yml"
        workflows = (
            (
                self.workflow(),
                "deploy-generated-pages",
                "success() && (github.event_name == 'push' || "
                "github.event_name == 'workflow_dispatch')",
            ),
            (
                fallback.read_text(encoding="utf-8"),
                "build-deploy",
                "success() && (github.event_name == 'workflow_dispatch' || "
                "github.event.workflow_run.event == 'push' || "
                "github.event.workflow_run.event == 'workflow_dispatch')",
            ),
        )
        for workflow, job, condition in workflows:
            with self.subTest(job=job):
                steps = yaml.safe_load(workflow)["jobs"][job]["steps"]
                deploy = [
                    i for i, step in enumerate(steps)
                    if step.get("uses", "").startswith("actions/deploy-pages@")
                ]
                hooks = [
                    (i, step) for i, step in enumerate(steps)
                    if step.get("uses", "").startswith("trvny/trvny/.github/actions/indexnow@")
                ]
                self.assertEqual(len(deploy), 1)
                self.assertEqual(len(hooks), 1)
                position, hook = hooks[0]
                self.assertGreater(position, deploy[0])
                self.assertEqual(" ".join(hook["if"].split()), "${{ " + condition + " }}")
                self.assertEqual(hook["with"]["site"], "feedseek")
                self.assertIs(hook["continue-on-error"], True)

    def test_feeds_are_restored_from_pages_and_never_committed(self):
        workflow = self.workflow()
        restore = workflow.split("- name: Restore published feeds from Pages", 1)[1]
        restore = restore.split("- name: Run feed tests", 1)[0]
        self.assertIn("tools/restore_published_feeds.py", restore)
        self.assertNotIn("continue-on-error: true", restore)
        self.assertLess(
            workflow.index("- name: Restore published feeds from Pages"),
            workflow.index("- name: Generate feeds"),
        )
        self.assertNotIn("FEEDSEEK_GIT_SNAPSHOT_HOURS", workflow)
        self.assertNotIn("steps.snapshot", workflow)
        triggers = workflow.split("concurrency:", 1)[0]
        self.assertIn("  push:", triggers)
        self.assertIn("  workflow_dispatch:", triggers)
        deploy = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "deploy-pages.yml").read_text(
            encoding="utf-8"
        )
        self.assertEqual(deploy.count("tools/restore_published_feeds.py"), 2)

    def test_failed_main_refresh_can_rebuild_only_when_no_newer_run(self):
        """Reject stale fallback deployments after newer refreshes."""
        deploy = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "deploy-pages.yml").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("  push:", deploy)
        self.assertIn("  workflow_dispatch:", deploy)
        self.assertIn('workflows: ["Update Feeds"]', deploy)
        self.assertIn('github.event.workflow_run.head_branch == \'main\'', deploy)
        self.assertIn('"push","schedule","workflow_dispatch"', deploy)
        self.assertIn("latest > SOURCE_RUN_ID", deploy)
        fallback_job = deploy.split("  check-fallback:", 1)[1].split("  build-deploy:", 1)[0]
        self.assertIn("actions: read", fallback_job)
        self.assertIn("contents: read", fallback_job)
        self.assertIn('"$current" != "$SOURCE_SHA"', deploy)
        self.assertIn("github.event.workflow_run.conclusion == 'failure'", deploy)
        self.assertIn("needs.check-fallback.outputs.allowed == 'true'", deploy)
        self.assertIn('select(.name == "Deploy fresh feeds to GitHub Pages")', deploy)
        self.assertIn("grep -qx success", deploy)
        self.assertIn("group: feedseek-pages-deploy", deploy)
        self.assertIn("github.event_name == 'pull_request'", deploy)

    def test_snapshot_requires_successful_deploy(self):
        """All main Pages deployments hold the shared lock through backup."""
        root = Path(__file__).resolve().parents[1]
        fallback = (root / ".github/workflows/deploy-pages.yml").read_text(encoding="utf-8")
        for workflow, job_name in (
            (self.workflow(), "deploy-generated-pages"), (fallback, "build-deploy")
        ):
            with self.subTest(job=job_name):
                job = yaml.safe_load(workflow)["jobs"][job_name]
                self.assertEqual(job["concurrency"]["group"], "feedseek-pages-deploy")
                self.assertIn("github.ref == 'refs/heads/main'", job["if"])
                steps = job["steps"]
                deploy = [i for i, step in enumerate(steps) if step.get("id") == "deploy"][0]
                backup = [i for i, step in enumerate(steps)
                          if step.get("id") == "publication_backup"][0]
                self.assertGreater(backup, deploy)
                self.assertEqual(steps[backup]["if"], "steps.deploy.outcome == 'success'")
                self.assertEqual(steps[backup]["uses"], "./.github/actions/backup-published-site")
                self.assertIn("steps.publication_backup.outcome != 'success'", steps[-1]["if"])
        self.assertIn('select(.name == "Deploy live artifact")', fallback)


if __name__ == "__main__":
    unittest.main()
