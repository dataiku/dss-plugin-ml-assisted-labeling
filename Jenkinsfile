pipeline {
   options {
        disableConcurrentBuilds()
   }
   agent { label 'dss-plugin-tests'}
   environment {
        PLUGIN_INTEGRATION_TEST_INSTANCE="$HOME/instance_config.json"
        UNIT_TEST_FILES_STATUS_CODE = sh(script: 'ls ./tests/*/unit/test*', returnStatus: true)
        INTEGRATION_TEST_FILES_STATUS_CODE = sh(script: 'ls ./tests/*/integration/test*', returnStatus: true)
   }
   stages {
      stage('Run Unit Tests') {
         when { environment name: 'UNIT_TEST_FILES_STATUS_CODE', value: "0"}
         steps {
            sh 'echo "Running unit tests"'
            catchError(stageResult: 'FAILURE') {
            sh """
               make unit-tests
               """
            }
            sh 'echo "Done with unit tests"'
         }
      }
      stage('Run Integration Tests') {
         when {
            allOf {
               environment name: "INTEGRATION_TEST_FILES_STATUS_CODE", value: "0"
               expression { !env.CHANGE_FORK }
            }
         }
         steps {
            lock(resource: "ml-assisted-labeling-pr-test-dss") {
               catchError(stageResult: "FAILURE") {
                  withCredentials([string(credentialsId: "ml-assisted-labeling-github-variables",
                                          variable: "GH_TOKEN")]) {
                     script {
                        env.PLUGIN_TEST_DSS_URL = sh(
                            script: "gh api repos/dataiku/dss-plugin-ml-assisted-labeling/actions/variables/PLUGIN_TEST_DSS_URL --jq .value",
                            returnStdout: true
                        ).trim()
                     }
                  }
                  sh '''
                     set -eu
                     : "${PLUGIN_TEST_DSS_URL:?Set PLUGIN_TEST_DSS_URL in GitHub repository variables}"
                     make integration-tests
                  '''
               }
            }
         }
      }
   }
   post {
     always {
        script {
           allure([
                    includeProperties: false,
                    jdk: '',
                    properties: [],
                    reportBuildPolicy: 'ALWAYS',
                    results: [[path: 'tests/allure_report']]
            ])

            def status = currentBuild.currentResult
            sh "file_name=\$(echo ${env.JOB_NAME} | tr '/' '-').status; touch \$file_name; echo \"${env.BUILD_URL};${env.CHANGE_TITLE};${env.CHANGE_AUTHOR};${env.CHANGE_URL};${env.BRANCH_NAME};${status};\" >> $HOME/daily-statuses/\$file_name"
            cleanWs()
        }
     }
   }
}
