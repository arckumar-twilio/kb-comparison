# AWS OpenSearch Domain Setup Guide

This guide walks through creating and configuring an AWS OpenSearch domain optimized for hybrid search with k-NN capabilities.

## Prerequisites

1. AWS Account with appropriate permissions
2. AWS CLI configured with your credentials
3. Access to AWS Console

## Step-by-Step Setup

### 1. Navigate to OpenSearch Service

1. Log into AWS Console
2. Search for "Amazon OpenSearch Service" or navigate to: https://console.aws.amazon.com/opensearch
3. Click "Create domain"

### 2. Domain Configuration

1. **Choose deployment type**:
   - For development/testing: Select "Development and testing"
   - For production: Select "Production" (higher cost but better availability)

2. **Domain name and version**:
   ```
   Domain name: your-domain-name (e.g., hybrid-search-poc)
   Engine version: OpenSearch 2.9 or later (for latest k-NN features)
   ```

3. **Data nodes**:
   - Instance type: Select one with k-NN support:
     - Development: `t3.medium.search` (minimum)
     - Production: `r6g.large.search` or higher
   - Number of nodes: 
     - Development: 1
     - Production: 3 (minimum for high availability)

4. **Storage configuration**:
   ```
   EBS volume type: gp3 (recommended)
   EBS storage size per node: 100 GB (adjust based on your data size)
   ```

### 3. Network Configuration

1. **Network**:
   - VPC access: 
     - Development: "Public access"
     - Production: "VPC access" (recommended)

2. **Fine-grained access control**:
   ```
   Enable fine-grained access control: Yes
   Create master user: Yes
   Master username: admin (or your choice)
   Master password: [Strong password]
   ```

3. **Access policy**:
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Principal": {
           "AWS": "arn:aws:iam::YOUR_ACCOUNT_ID:root"
         },
         "Action": "es:*",
         "Resource": "arn:aws:es:REGION:YOUR_ACCOUNT_ID:domain/DOMAIN_NAME/*"
       }
     ]
   }
   ```

### 4. k-NN Configuration

1. Enable k-NN plugin (automatically enabled in newer versions)
2. Configure k-NN specific settings:
   ```
   knn: true
   knn.algo_param.ef_search: 100
   ```

### 5. Encryption and Monitoring

1. **Encryption**:
   ```
   Enable encryption at rest: Yes
   Enable node-to-node encryption: Yes
   ```

2. **Logging and monitoring**:
   ```
   Enable slow logs: Yes
   Enable error logs: Yes
   ```

## Post-Creation Setup

After your domain is active (may take 15-20 minutes):

1. **Get Domain Endpoint**:
   - Navigate to your domain in AWS Console
   - Look for "Domain endpoint (IPv4)" in the domain overview
   - Copy this endpoint URL - it will look something like: `search-domain-name-xxxxxxxxxxxx.region.es.amazonaws.com`
   - Update your `.env` file:
     ```
     # The OPENSEARCH_HOST should be exactly what you see under "Domain endpoint (IPv4)"
     # Do NOT include https:// or any path
     OPENSEARCH_HOST=search-domain-name-xxxxxxxxxxxx.region.es.amazonaws.com
     
     # Port is always 443 when encryption is enabled (recommended)
     # You don't need to change this value
     OPENSEARCH_PORT=443
     
     AWS_REGION=your-region
     ```

   Note: The port (443) is standard for AWS OpenSearch Service when encryption is enabled, which is the recommended and default configuration. You don't need to look this up or change it.

2. **Configure IAM Role**:
   ```json
   {
       "Version": "2012-10-17",
       "Statement": [
           {
               "Effect": "Allow",
               "Action": [
                   "es:ESHttp*"
               ],
               "Resource": [
                   "arn:aws:es:REGION:ACCOUNT_ID:domain/DOMAIN_NAME/*"
               ]
           }
       ]
   }
   ```

3. **Test Connection**:
   ```bash
   curl -X GET https://your-domain-endpoint/_cluster/health -u admin:your-password
   ```

## Cost Management

1. **Development/Testing**:
   - Use t3.medium.search instances
   - Single node deployment
   - Scale down when not in use
   - Estimated cost: $30-50/month

2. **Production**:
   - Use r6g.large.search or higher
   - Multi-node deployment (3+)
   - Enable UltraWarm for less frequently accessed data
   - Estimated cost: $200+/month

## Monitoring and Maintenance

1. **CloudWatch Metrics to Monitor**:
   - FreeStorageSpace
   - CPUUtilization
   - JVMMemoryPressure
   - KNNQueryLatency
   - KNNCircuitBreakerTriggered

2. **Set up Alerts**:
   ```
   FreeStorageSpace < 25%
   CPUUtilization > 80%
   JVMMemoryPressure > 80%
   ```

## Troubleshooting

1. **Common Issues**:
   - Connection timeout: Check security group rules
   - Authentication failed: Verify credentials in .env
   - k-NN queries slow: Adjust ef_search parameter
   - Out of memory: Check JVM settings and data size

2. **Support Resources**:
   - AWS OpenSearch Documentation
   - AWS Support (if enabled)
   - Community Forums

## Security Best Practices

1. Use VPC for production deployments
2. Enable all encryption options
3. Use IAM roles instead of direct credentials
4. Regularly rotate master user password
5. Monitor security events via CloudWatch

## Next Steps

After domain creation:
1. Initialize your index with the correct mapping (defined in `opensearch_client.py`)
2. Test ingestion with a small dataset
3. Monitor performance and adjust settings as needed 