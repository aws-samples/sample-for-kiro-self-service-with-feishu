# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Shared test defaults.

The shipped defaults are fail-closed (ALLOWED_GROUPS empty = only KIRO_GROUP_NAME can be requested,
REQUIRE_FEISHU_EMAIL_MATCH = true). Most tests exercise other behaviour with synthetic groups and
emails, so they run with an explicit allow list and the email check off. Tests for those two
switches set them explicitly (see test_group_allowlist.py and test_api_e2e.py).
"""
import pytest

from app.config import settings

TEST_GROUPS = "Q,team-a,kiro-pool-test,Admins-test,no-such-group"


@pytest.fixture(autouse=True)
def _permissive_test_defaults(monkeypatch):
    monkeypatch.setattr(settings, "allowed_groups", TEST_GROUPS)
    monkeypatch.setattr(settings, "require_feishu_email_match", False)
