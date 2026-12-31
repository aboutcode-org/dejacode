#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

from urllib.parse import urlparse

from workflow.integrations.base import BaseIntegration

SOURCEHUT_GRAPHQL_API_URL = "https://todo.sr.ht/query"


class SourceHutIntegration(BaseIntegration):
    """A SourceHut integration using GraphQL for issue creation and updates."""

    api_url = SOURCEHUT_GRAPHQL_API_URL
    open_status = "REPORTED"
    closed_status = "RESOLVED"

    def get_headers(self):
        token = self.dataspace.get_configuration(field_name="sourcehut_token")
        if not token:
            raise ValueError("The sourcehut_token is not set on the Dataspace.")
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def sync(self, request):
        """Sync the given request with SourceHut by creating or updating a ticket."""
        try:
            project = self.extract_sourcehut_project(request.request_template.issue_tracker_id)
        except ValueError as error:
            raise ValueError(f"Invalid SourceHut project URL: {error}")

        external_issue = request.external_issue

        if external_issue:
            self.update_issue(
                repo_id=external_issue.repo,
                issue_id=external_issue.issue_id,
                title=self.make_issue_title(request),
                body=self.make_issue_body(request),
                state=self.get_status(request),
            )
        else:
            issue = self.create_issue(
                repo_id=project,
                title=self.make_issue_title(request),
                body=self.make_issue_body(request),
            )
            request.link_external_issue(
                platform="sourcehut",
                repo=project,
                issue_id=issue["id"],
            )

    def get_tracker_id(self, project):
        """Return the tracker ID for a SourceHut project (e.g., "~user/my-project")."""
        owner, tracker_name = project.split("/")
        # Looked up under its owner: the trackers of the token account may include
        # another tracker with the same name.
        query = """
        query GetTracker($username: String!, $name: String!) {
            user(username: $username) {
                tracker(name: $name) {
                    id
                }
            }
        }
        """
        variables = {"username": owner.removeprefix("~"), "name": tracker_name}
        response = self.post(self.api_url, json={"query": query, "variables": variables})

        # A token without the PROFILE scope gets errors along a null user.
        retrieve_error = "Could not retrieve tracker from SourceHut, check the token scopes."
        try:
            if response.get("errors"):
                raise ValueError(retrieve_error)
            user = response["data"]["user"]
        except (AttributeError, KeyError, TypeError):
            raise ValueError(retrieve_error)

        tracker = (user or {}).get("tracker")
        if not tracker:
            raise ValueError(f"No tracker found with name: {project}")
        return tracker["id"]

    def create_issue(self, repo_id, title, body=""):
        """Create a new SourceHut ticket via GraphQL."""
        mutation = """
        mutation SubmitTicket($trackerId: Int!, $input: SubmitTicketInput!) {
            submitTicket(trackerId: $trackerId, input: $input) {
                id
                subject
            }
        }
        """
        variables = {
            "trackerId": self.get_tracker_id(repo_id),
            "input": {"subject": title, "body": body},
        }
        response = self.post(
            self.api_url,
            json={"query": mutation, "variables": variables},
        )
        return response.get("data", {}).get("submitTicket")

    def update_issue(self, repo_id, issue_id, title=None, body=None, state=None):
        """Update an existing SourceHut ticket via GraphQL."""
        mutation = """
        mutation UpdateTicket($trackerId: Int!, $ticketId: Int!, $input: UpdateTicketInput!) {
            updateTicket(trackerId: $trackerId, ticketId: $ticketId, input: $input) {
                id
                subject
                body
                status
                resolution
            }
        }
        """
        input_data = {}
        if title:
            input_data["subject"] = title
        if body:
            input_data["body"] = body

        if not input_data:
            raise ValueError("At least one of 'title' or 'body' must be provided.")

        tracker_id = self.get_tracker_id(repo_id)
        ticket_id = int(issue_id)

        variables = {
            "trackerId": tracker_id,
            "ticketId": ticket_id,
            "input": input_data,
        }

        response = self.post(
            self.api_url,
            json={"query": mutation, "variables": variables},
        )

        updated_ticket = response.get("data", {}).get("updateTicket")

        if state and state != updated_ticket.get("status"):
            self.update_ticket_status(tracker_id, ticket_id, state)

        return updated_ticket

    def update_ticket_status(self, tracker_id, ticket_id, status):
        """Update the status or resolution of a SourceHut ticket via GraphQL."""
        mutation = """
        mutation UpdateTicketStatus($trackerId: Int!, $ticketId: Int!, $input: UpdateStatusInput!) {
            updateTicketStatus(trackerId: $trackerId, ticketId: $ticketId, input: $input) {
                id
                ticket {
                    id
                    subject
                    status
                    resolution
                }
            }
        }
        """
        input_data = {"status": status}

        if status == self.closed_status:
            input_data["resolution"] = "CLOSED"

        variables = {
            "trackerId": tracker_id,
            "ticketId": int(ticket_id),
            "input": input_data,
        }

        response = self.post(
            self.api_url,
            json={"query": mutation, "variables": variables},
        )
        return response.get("data", {}).get("updateTicketStatus")

    def post_comment(self, repo_id, issue_id, comment_body, base_url=None):
        """Post a comment on an existing SourceHut ticket."""
        mutation = """
        mutation SubmitComment($trackerId: Int!, $ticketId: Int!, $input: SubmitCommentInput!) {
            submitComment(trackerId: $trackerId, ticketId: $ticketId, input: $input) {
                id
                created
                ticket {
                    id
                    subject
                }
            }
        }
        """
        variables = {
            "trackerId": self.get_tracker_id(repo_id),
            "ticketId": int(issue_id),
            "input": {"text": comment_body},
        }

        response = self.post(
            self.api_url,
            json={"query": mutation, "variables": variables},
        )
        return response.get("data", {}).get("submitComment")

    @staticmethod
    def extract_sourcehut_project(url):
        """Extract the project slug (e.g., ~user/project-name) from a SourceHut URL."""
        parsed = urlparse(url)
        if "todo.sr.ht" not in parsed.netloc:
            raise ValueError("URL does not point to SourceHut's todo system.")

        path_parts = [p for p in parsed.path.split("/") if p]
        if len(path_parts) < 2 or not path_parts[0].startswith("~"):
            raise ValueError("Invalid SourceHut path format. Expected: ~user/project")

        return f"{path_parts[0]}/{path_parts[1]}"
