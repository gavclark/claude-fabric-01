# Set up the service principal

A service principal is an account for software instead of a person. GitHub Actions will use this one to deploy to Fabric.

There is **no password to create or store**. GitHub proves its identity to Azure each time it runs, and Azure trusts only this repository.

Checked against Microsoft's and GitHub's documentation on 22 December 2026. The steps haven't been run end to end yet, and portal labels do change, so step 8 tests the result.

## What you need

| For | You need |
|---|---|
| Steps 1 and 5 | Application Developer role in Microsoft Entra, or higher |
| Step 2 | Groups Administrator or User Administrator role |
| Step 3 | Fabric administrator role |
| Step 4 | Admin or Member role in the Dev workspace |
| Steps 5 to 8 | A GitHub repository with this code pushed to `dev`, admin access to it, and the [GitHub CLI](https://cli.github.com/) |

In a company tenant, different people may hold these roles. You can send each step to the right person.

**Private repository on a free GitHub plan?** Environments aren't available there. Read [Without GitHub environments](#without-github-environments) before step 5.

## Step 1: Register the application

1. Sign in to the [Azure portal](https://portal.azure.com) and search for **App registrations**.
2. Select **New registration**.
3. Name it `sp-fabric-framework-deploy`.
4. Under **Supported account types**, choose **Single tenant only**.
5. Leave **Redirect URI** empty and select **Register**.
6. From the **Overview** page, note these two values:
   - **Application (client) ID**
   - **Directory (tenant) ID**

Registering the app also creates its service principal. You don't need to add API permissions or a client secret.

## Step 2: Put it in a security group

Fabric grants the setting in step 3 to groups, so the service principal needs one.

1. In the Azure portal, search for **Microsoft Entra ID**, then open **Groups**.
2. Select **New group**.
3. Set **Group type** to **Security** and name it `sg-fabric-service-principals`.
4. Under **Members**, search for `sp-fabric-framework-deploy` and select it.
5. Select **Create**.

## Step 3: Allow it to use Fabric

1. Sign in to [Fabric](https://app.fabric.microsoft.com) as a Fabric administrator.
2. Open **OneLake catalog**, then **Govern**, **Configurations** and **Tenant settings**. In some tenants this is still under **Settings** (the gear icon) and **Admin portal**.
3. Under **Developer settings**, find **Service principals can call Fabric public APIs**.
4. If it's already on for the entire organisation, leave it alone, as other tools may rely on that.
5. Otherwise turn it on, choose **Specific security groups**, add `sg-fabric-service-principals` and select **Apply**.

Leave **Service principals can create workspaces, connections, and deployment pipelines** as it is. You create the workspaces yourself, so this account doesn't need that power.

Allow some time for the change to take effect.

## Step 4: Give it access to the Dev workspace

1. Open the Dev workspace in Fabric and select **Manage access**.
2. Select **Add people or groups**.
3. Search for `sp-fabric-framework-deploy`. Add the service principal itself, not the group, so each workspace stays separate.
4. Choose **Contributor** and select **Add**.
5. Copy the workspace ID from the browser address. It's the long ID after `/groups/`.

## Step 5: Make Azure trust this repository

Azure must be told the exact identity GitHub will present. For repositories created after 15 July 2026 it includes two ID numbers.

1. Get the owner's number, putting your own names in place of `OWNER/REPO`:

   ```powershell
   gh api repos/OWNER/REPO --jq .owner.id
   ```

2. Get the repository's number:

   ```powershell
   gh api repos/OWNER/REPO --jq .id
   ```

3. Write out the subject in this form, with no spaces:

   ```text
   repo:OWNER@OWNER_ID/REPO@REPO_ID:environment:dev
   ```

   For example: `repo:octo-org@123456/octo-repo@456789:environment:dev`

4. In the Azure portal, open the app from step 1 and go to **Certificates & secrets**, then **Federated credentials**.
5. Select **Add credential** and choose the scenario **Other issuer**. The GitHub scenario fills in the subject for you, possibly in the older format without the numbers.
6. Fill in the form and select **Add**:

   | Field | Value |
   |---|---|
   | Issuer | `https://token.actions.githubusercontent.com` |
   | Type, if asked | Explicit subject identifier |
   | Value (subject identifier) | The text from point 3 |
   | Name | `github-dev` |
   | Audience | `api://AzureADTokenExchange` |

Upper and lower case must match exactly.

## Step 6: Create the GitHub environment

1. In the GitHub repository, open **Settings**, then **Environments**.
2. Select **New environment** and name it `dev`.
3. Under **Environment secrets**, add these three:

   | Name | Value |
   |---|---|
   | `AZURE_CLIENT_ID` | Application (client) ID from step 1 |
   | `AZURE_TENANT_ID` | Directory (tenant) ID from step 1 |
   | `FABRIC_WORKSPACE_ID` | Workspace ID from step 4 |

These are IDs, not passwords. Storing them as secrets keeps them out of the logs if the repository becomes public.

## Step 7: Check the default branch

GitHub only offers the test if its workflow is on the default branch.

1. In GitHub, open **Settings**, then **General**.
2. Under **Default branch**, check that it says `dev`. Change it if not.

## Step 8: Test it

1. In GitHub, open **Actions** and choose **Check Fabric access**.
2. Select **Run workflow**.

A green tick and `Signed in and reached the workspace.` mean it's working. The test only reads; it doesn't check that the account can deploy.

| If you see | Check |
|---|---|
| `AADSTS700213`, or no matching federated identity | The subject in step 5. The error shows what GitHub sent, so compare the two. |
| `AADSTS700016`, or application not found | Both IDs in step 6 |
| `401` or `403` from Fabric | Steps 2 to 4. If they're right, wait a while and try again. |
| `404` | The workspace ID in step 6 |
| No **Run workflow** button | Step 7 |

## Add Test, UAT and Prod later

For each one, repeat step 4 on its workspace, step 5 with a new credential ending `:environment:test` (or `uat`, `prod`), and step 6 with a matching environment.

Before real data reaches Prod:

- Use a **separate** service principal for Prod, so a mistake in Dev can't touch it.
- Add **required reviewers** to the `prod` environment in GitHub, if your plan offers them.

## Without GitHub environments

On a private repository with a free plan, tie the trust to the `dev` branch instead:

1. In step 5, end the subject with `:ref:refs/heads/dev` in place of `:environment:dev`.
2. In step 6, add the secrets under **Settings**, **Secrets and variables**, **Actions**.
3. Delete the line `environment: dev` from `.github/workflows/check-fabric-access.yml`.

This is enough for Dev. Separate approvals for Prod need environments, so plan to upgrade or make the repository public before then.

## Remove access

To cut off access straight away, delete the credential under **Federated credentials**, and remove the account from the workspace under **Manage access**.

## References

- [Register an application](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-register-app)
- [Fabric developer tenant settings](https://learn.microsoft.com/en-us/fabric/admin/service-admin-portal-developer)
- [Trust an external identity provider](https://learn.microsoft.com/en-us/entra/workload-id/workload-identity-federation-create-trust)
- [GitHub identity format](https://docs.github.com/en/actions/reference/security/oidc)
- [GitHub environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)
