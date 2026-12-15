import os
import yaml
import unittest


class TestReleasePhase1Infra(unittest.TestCase):
    def test_helm_chart_and_values(self):
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        helm_dir = os.path.join(root, "deploy", "helm", "nl2sql")

        with open(os.path.join(helm_dir, "Chart.yaml"), "r", encoding="utf-8") as f:
            chart = yaml.safe_load(f)
        self.assertEqual(chart["name"], "nl2sql")
        self.assertEqual(chart["apiVersion"], "v2")

        with open(os.path.join(helm_dir, "values.yaml"), "r", encoding="utf-8") as f:
            values = yaml.safe_load(f)
        self.assertEqual(values["backend"]["probes"]["livenessPath"], "/api/health")
        self.assertEqual(values["backend"]["probes"]["readinessPath"], "/api/ready")
        self.assertTrue(values["autoscaling"]["enabled"])

        for tpl in [
            "backend-deployment.yaml",
            "frontend-deployment.yaml",
            "services.yaml",
            "hpa.yaml",
            "ingress.yaml",
        ]:
            self.assertTrue(os.path.exists(os.path.join(helm_dir, "templates", tpl)))

    def test_terraform_iac_files(self):
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        tf_dir = os.path.join(root, "deploy", "terraform")
        for fname in ["main.tf", "variables.tf", "outputs.tf"]:
            self.assertTrue(os.path.exists(os.path.join(tf_dir, fname)))

        with open(os.path.join(tf_dir, "main.tf"), "r", encoding="utf-8") as f:
            main_tf = f.read()
        self.assertIn("helm_release", main_tf)
        self.assertIn("kubernetes_secret", main_tf)


if __name__ == "__main__":
    unittest.main()
