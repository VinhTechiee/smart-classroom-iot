// Script Transformation on the dedicated lab entity's telemetry ingress branch.
// Connect Success to Save Timeseries. Keep the standard telemetry branch in place.
return {
    msg: {
        benchmarkReceipt: JSON.stringify({
            deviceId: msg.deviceId,
            messageId: msg.benchmarkMessageId,
            receivedAt: Date.now()
        })
    },
    metadata: metadata,
    msgType: msgType
};
