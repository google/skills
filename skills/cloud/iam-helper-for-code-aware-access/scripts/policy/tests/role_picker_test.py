import unittest

from fakes import policyassist
from policyassist import client as policyassist_client
from policyassist import role_picker


class TestRolePickerClient(unittest.TestCase):

  def setUp(self):
    super().setUp()
    self.fake = policyassist.FakePolicyAssistSession()

  def test_resolve_iam_roles_empty_permissions(self):
    client = role_picker.RolePickerClient(
        cloud_project_id="my-project", session=self.fake
    )
    res = client.resolve_iam_roles([])
    self.assertEqual(res, role_picker.ResolveIamRolesResponse())
    self.assertEqual(self.fake.requests, [])

  def test_resolve_iam_roles_success(self):
    self.fake.resolve_roles_responses = [{
        "roles": [{
            "name": "roles/storage.admin",
            "roleType": "ROLE_TYPE_PREDEFINED",
            "grantableScopes": ["projects"],
        }],
        "reasoning": "Resolved roles",
    }]

    client = role_picker.RolePickerClient(
        cloud_project_id="my-project", session=self.fake
    )
    res = client.resolve_iam_roles(
        ["storage.buckets.list", "storage.buckets.get", "storage.buckets.get"]
    )

    self.assertEqual(res.reasoning, "Resolved roles")
    self.assertEqual(
        res.roles,
        [
            role_picker.Role(
                name="roles/storage.admin",
                role_type="ROLE_TYPE_PREDEFINED",
                grantable_scopes=["projects"],
            )
        ],
    )

    (request,) = self.fake.requests
    self.assertEqual(request.method, "POST")
    self.assertEqual(
        request.url,
        "https://policyassist.googleapis.com/v1:resolveIamRoles",
    )
    self.assertEqual(
        request.headers,
        {"Content-Type": "application/json"},
    )
    self.assertEqual(
        request.json,
        {"permissions": ["storage.buckets.get", "storage.buckets.list"]},
    )

  def test_resolve_iam_roles_multiple_calls(self):
    self.fake.resolve_roles_responses = [
        {"roles": [{"name": "roles/storage.viewer"}]},
        {"roles": [{"name": "roles/storage.admin"}]},
    ]

    client = role_picker.RolePickerClient(
        cloud_project_id="my-project", session=self.fake
    )
    first = client.resolve_iam_roles(["storage.buckets.get"])
    second = client.resolve_iam_roles(["storage.buckets.delete"])

    self.assertEqual([r.name for r in first.roles], ["roles/storage.viewer"])
    self.assertEqual([r.name for r in second.roles], ["roles/storage.admin"])

  def test_resolve_iam_roles_api_error(self):
    self.fake.error_response = policyassist.FakeResponse(403, text="Forbidden")

    client = role_picker.RolePickerClient(
        cloud_project_id="my-project", session=self.fake
    )
    with self.assertRaises(policyassist_client.PolicyAssistError) as ctx:
      client.resolve_iam_roles(["storage.buckets.create"])
    self.assertIn("API Error 403", str(ctx.exception))

  def test_resolve_iam_roles_custom_url(self):
    self.fake.resolve_roles_responses = [{}]
    client = role_picker.RolePickerClient(
        cloud_project_id="my-project",
        policyassist_url="https://test.policyassist.googleapis.com/v1/",
        session=self.fake,
    )
    client.resolve_iam_roles(["storage.buckets.create"])

    (request,) = self.fake.requests
    self.assertEqual(
        request.url,
        "https://test.policyassist.googleapis.com/v1:resolveIamRoles",
    )


if __name__ == "__main__":
  unittest.main()
