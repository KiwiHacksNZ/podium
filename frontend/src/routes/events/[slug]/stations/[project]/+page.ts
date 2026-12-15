import { error } from "@sveltejs/kit";
import type { PageLoad } from "./$types";
import { client, ProjectsService } from "$lib/client/sdk.gen";

export const load: PageLoad = async ({ fetch, params }) => {
  client.setConfig({ fetch });

  const {
    data: project,
    error: err,
    response,
  } = await ProjectsService.getProjectEndpointProjectsProjectIdGet({
    path: { project_id: params.project },
    throwOnError: false,
  });

  if (err || !project) {
    throw error(response?.status ?? 500, "Project not found");
  }
  return { project };
};
