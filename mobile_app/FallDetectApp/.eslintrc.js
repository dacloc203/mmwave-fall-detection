module.exports = {
  root: true,
  extends: '@react-native',
  rules: {
    // `void promise;` marks an intentional fire-and-forget call.
    'no-void': ['warn', { allowAsStatement: true }],
  },
};
