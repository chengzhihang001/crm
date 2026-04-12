<template>
  <div class="not-found">
    <h1>404</h1>
    <p>页面不存在</p>
    <el-button type="primary" @click="$router.push('/')">返回首页</el-button>
  </div>
</template>

<style scoped>
.not-found {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100vh;
}

.not-found h1 {
  font-size: 100px;
  color: #409EFF;
  margin-bottom: 20px;
}

.not-found p {
  font-size: 20px;
  color: #606266;
  margin-bottom: 30px;
}
</style>