// Copied only to the disposable JENKINS_HOME created by run_jenkins.py.
import jenkins.model.Jenkins
import org.jenkinsci.plugins.workflow.job.WorkflowJob
import org.jenkinsci.plugins.workflow.cps.CpsFlowDefinition

def controller = Jenkins.get()
def home = controller.rootDir
assert new File(home, 'cloudops-local-only').isFile()
assert controller.items.isEmpty()
assert controller.isUseSecurity()
controller.setSlaveAgentPort(-1)
controller.numExecutors = 1
controller.updateCenter.sites.clear()
def job = controller.createProject(WorkflowJob, 'cloudops-local')
def workspace = controller.getWorkspaceFor(job)
assert workspace.remote == new File(home, 'workspace/cloudops-local').absolutePath
job.definition = new CpsFlowDefinition(workspace.child('ci/Jenkinsfile.windows').readToString(), true)
job.save()
def future = job.scheduleBuild2(0)
Thread.startDaemon('cloudops-local-result') {
    def result = new File(home, 'result.tmp')
    try {
        result.text = future.get().result.toString()
    } catch (Exception failure) {
        result.text = 'JOB_ERROR'
        throw failure
    } finally {
        assert result.renameTo(new File(home, 'result.txt'))
    }
}
